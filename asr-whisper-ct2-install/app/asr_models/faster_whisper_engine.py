import logging
import time
from io import StringIO
from threading import Thread
from typing import BinaryIO, Optional, Union

from faster_whisper import WhisperModel

from app.asr_models.asr_model import ASRModel
from app.config import CONFIG
from app.utils import ResultWriter, WriteJSON, WriteSRT, WriteTSV, WriteTXT, WriteVTT, pad_or_trim

logger = logging.getLogger("faster-whisper")


class FasterWhisperASR(ASRModel):

    @staticmethod
    def _cuda_device_count() -> int:
        try:
            import ctranslate2

            return int(ctranslate2.get_cuda_device_count())
        except Exception as e:  # noqa: BLE001 - missing driver/libs must not crash auto mode
            logger.warning("CUDA detection failed: %s", e)
            return 0

    @staticmethod
    def _cpu_compute_type(requested: Optional[str]) -> str:
        # CTranslate2 on CPU supports int8/float32 (float16 is not usable there).
        if requested in ("int8", "float32"):
            return requested
        if requested == "float16":
            logger.warning("ASR_QUANTIZATION=float16 is not supported on CPU; using int8")
        return "int8"

    def _create_model(self, device: str, compute_type: str) -> WhisperModel:
        return WhisperModel(
            model_size_or_path=CONFIG.MODEL_NAME,
            device=device,
            compute_type=compute_type,
            download_root=CONFIG.MODEL_PATH,
        )

    def load_model(self):
        backend = CONFIG.BACKEND
        requested_qt = CONFIG.MODEL_QUANTIZATION_REQUESTED
        model = None
        device = "cpu"
        compute_type = "int8"

        if backend == "cpu":
            device = "cpu"
            compute_type = self._cpu_compute_type(requested_qt)
            model = self._create_model(device, compute_type)
        elif backend == "cuda":
            device = "cuda"
            compute_type = requested_qt or "float16"
            model = self._create_model(device, compute_type)
        else:  # auto: try CUDA first, then CPU
            if self._cuda_device_count() > 0:
                cuda_qt = requested_qt or "float16"
                try:
                    model = self._create_model("cuda", cuda_qt)
                    device = "cuda"
                    compute_type = cuda_qt
                except Exception as e:  # noqa: BLE001 - fall back to CPU on any CUDA init failure
                    logger.warning("AC_BACKEND=auto: CUDA load failed (%s); falling back to CPU", e)
                    model = None
            else:
                logger.info("AC_BACKEND=auto: no CUDA devices detected; using CPU")

            if model is None:
                device = "cpu"
                compute_type = self._cpu_compute_type(requested_qt)
                model = self._create_model(device, compute_type)

        self.model = model
        CONFIG.DEVICE = device
        CONFIG.MODEL_QUANTIZATION = compute_type
        logger.info(
            "faster-whisper model loaded: model=%s device=%s compute_type=%s (AC_BACKEND=%s)",
            CONFIG.MODEL_NAME,
            device,
            compute_type,
            backend,
        )

        Thread(target=self.monitor_idleness, daemon=True).start()

    def transcribe(
        self,
        audio,
        task: Union[str, None],
        language: Union[str, None],
        initial_prompt: Union[str, None],
        vad_filter: Union[bool, None],
        word_timestamps: Union[bool, None],
        options: Union[dict, None],
        output,
        vad_parameters: Optional[dict] = None,
    ):
        self.last_activity_time = time.time()

        with self.model_lock:
            if self.model is None:
                self.load_model()

        options_dict = {"task": task, "beam_size": CONFIG.BEAM_SIZE}
        if language:
            options_dict["language"] = language
        if initial_prompt:
            options_dict["initial_prompt"] = initial_prompt
        if vad_filter:
            options_dict["vad_filter"] = True
            if vad_parameters:
                options_dict["vad_parameters"] = vad_parameters
        if word_timestamps:
            options_dict["word_timestamps"] = True

        logger.info("Calling model.transcribe() with options: %s", options_dict)
        t_start = time.time()

        with self.model_lock:
            segments = []
            text = ""
            segment_generator, info = self.model.transcribe(audio, **options_dict)
            for segment in segment_generator:
                segments.append(segment)
                text = text + segment.text

        elapsed = time.time() - t_start
        audio_duration = getattr(info, "duration", len(audio) / 16000.0)
        n_segments = len(segments)

        logger.info(
            "Transcription complete: language=%s (prob=%.2f), segments=%d, duration=%.1fs, wall_time=%.1fs, rtf=%.2f",
            info.language,
            info.language_probability,
            n_segments,
            audio_duration,
            elapsed,
            elapsed / audio_duration if audio_duration > 0 else 0,
        )

        result = {"language": options_dict.get("language", info.language), "segments": segments, "text": text}

        output_file = StringIO()
        self.write_result(result, output_file, output)
        output_file.seek(0)

        return output_file

    def language_detection(self, audio):

        self.last_activity_time = time.time()

        with self.model_lock:
            if self.model is None:
                self.load_model()

        audio = pad_or_trim(audio)

        with self.model_lock:
            _segments, info = self.model.transcribe(audio, beam_size=CONFIG.BEAM_SIZE)
            detected_lang_code = info.language
            detected_language_confidence = info.language_probability

        return detected_lang_code, detected_language_confidence

    def write_result(self, result: dict, file: BinaryIO, output: Union[str, None]):
        if output == "srt":
            WriteSRT(ResultWriter).write_result(result, file=file)
        elif output == "vtt":
            WriteVTT(ResultWriter).write_result(result, file=file)
        elif output == "tsv":
            WriteTSV(ResultWriter).write_result(result, file=file)
        elif output == "json":
            WriteJSON(ResultWriter).write_result(result, file=file)
        else:
            WriteTXT(ResultWriter).write_result(result, file=file)
