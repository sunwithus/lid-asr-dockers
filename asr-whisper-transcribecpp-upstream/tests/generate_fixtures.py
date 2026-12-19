"""Создаёт локальные WAV для проверки отсутствия галлюцинаций."""
from pathlib import Path
from array import array
import random
import wave

ROOT = Path(__file__).resolve().parent / "audio"
ROOT.mkdir(parents=True, exist_ok=True)
RATE = 16000
rng = random.Random(20261218)

for name, seconds, noise in (
    ("silence.wav", 5, False),
    ("long_silence.wav", 35, False),
    ("noise.wav", 20, True),
):
    pcm16 = array("h")
    if noise:
        pcm16.extend(
            int(max(-0.03, min(0.03, rng.gauss(0.0, 0.008))) * 32767)
            for _ in range(RATE * seconds)
        )
    else:
        pcm16.extend([0] * (RATE * seconds))
    with wave.open(str(ROOT / name), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(RATE)
        target.writeframes(pcm16.tobytes())

# Два одинаковых речевых фрагмента через 35 секунд тишины: проверка packed-VAD,
# восстановления исходных таймкодов и отсутствия текста на длинной паузе.
with wave.open(str(ROOT / "jfk.wav"), "rb") as source:
    assert source.getnchannels() == 1 and source.getsampwidth() == 2
    assert source.getframerate() == RATE
    speech = source.readframes(source.getnframes())
with wave.open(str(ROOT / "speech_silence_speech.wav"), "wb") as target:
    target.setnchannels(1)
    target.setsampwidth(2)
    target.setframerate(RATE)
    target.writeframes(speech)
    target.writeframes(bytes(RATE * 35 * 2))
    target.writeframes(speech)
