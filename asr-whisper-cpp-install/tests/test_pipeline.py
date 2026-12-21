from __future__ import annotations

import unittest

import numpy as np

from app.pipeline import Piece, Span, deduplicate_adjacent, join_text, map_sample, map_segment_milliseconds, plan_chunks
from app.vad import VadParameterError, native_vad_options, normalize_vad_parameters


class PipelineTests(unittest.TestCase):
    def test_plan_chunks_preserves_all_samples(self):
        chunks = plan_chunks([Span(0, 16000), Span(32000, 48000)], 50000, 24000)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(sum(c.packed_samples for c in chunks), 32000)
        self.assertEqual(chunks[0].spans, (Span(0, 16000),))
        self.assertEqual(chunks[1].spans, (Span(32000, 48000),))

    def test_long_span_is_bounded(self):
        chunks = plan_chunks([Span(10, 100)], 100, 30)
        self.assertEqual([c.packed_samples for c in chunks], [30, 30, 30])
        self.assertEqual(chunks[-1].spans[-1], Span(70, 100))

    def test_long_span_splits_at_quiet_pause(self):
        pcm = np.full(100000, 0.5, dtype=np.float32)
        pcm[64000:66000] = 0.0
        chunks = plan_chunks([Span(0, 100000)], 100000, 70000, pcm=pcm)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(chunks[0].spans[0].start, 0)
        cut = chunks[0].spans[0].end
        self.assertTrue(60000 <= cut <= 70000, f"unexpected split at {cut}")
        self.assertEqual(sum(c.packed_samples for c in chunks), 100000)

    def test_default_vad_profile(self):
        p = normalize_vad_parameters()
        self.assertEqual(p["threshold"], 0.2)
        self.assertIsNone(p["neg_threshold"])
        self.assertEqual(p["min_silence_duration_ms"], 1000)
        self.assertEqual(p["speech_pad_ms"], 800)
        self.assertEqual(p["max_speech_duration_s"], 15.0)
        native = native_vad_options(p)
        self.assertEqual(native["neg_threshold"], -1.0)
        self.assertEqual(native["min_silence_ms"], 1000)
        self.assertEqual(native["max_speech_ms"], 15000)

    def test_timeline_mapping_across_removed_silence(self):
        pieces = (
            Piece(100, 200, 0, 100),
            Piece(1000, 1100, 100, 200),
        )
        self.assertEqual(map_sample(50, pieces), 150)
        self.assertEqual(map_sample(100, pieces), 1000)
        self.assertEqual(map_sample(100, pieces, is_end=True), 200)
        self.assertEqual(map_sample(150, pieces), 1050)
        self.assertEqual(map_sample(200, pieces, is_end=True), 1100)

    def test_segment_boundary_snaps_across_removed_silence(self):
        pieces = (
            Piece(0, 16000, 0, 16000),
            Piece(720000, 736000, 16000, 32000),
        )
        start, end = map_segment_milliseconds(990, 1500, pieces)
        self.assertEqual(start, 45.0)
        self.assertEqual(end, 45.5)
        start, end = map_segment_milliseconds(0, 1000, pieces)
        self.assertEqual((start, end), (0.0, 1.0))

    def test_join_and_dedup(self):
        self.assertEqual(join_text(["hello", "world", "!"]), "hello world!")
        self.assertEqual(join_text(["你好", "世界"]), "你好世界")
        segments = [{"text": "Да"}, {"text": " да "}, {"text": "Нет"}]
        cleaned, dropped = deduplicate_adjacent(segments)
        self.assertEqual(dropped, 1)
        self.assertEqual([s["text"] for s in cleaned], ["Да", "Нет"])
        repeated = [
            {"start": 0.0, "end": 10.0, "text": "Одна и та же фраза"},
            {"start": 45.0, "end": 55.0, "text": "Одна и та же фраза"},
        ]
        cleaned, dropped = deduplicate_adjacent(repeated)
        self.assertEqual(dropped, 0)
        self.assertEqual(len(cleaned), 2)

    def test_vad_contract_mapping(self):
        p = normalize_vad_parameters({"onset": 0.3, "max_speech_duration_s": 28})
        native = native_vad_options(p)
        self.assertEqual(native["threshold"], 0.3)
        self.assertEqual(native["max_speech_ms"], 28000)
        self.assertEqual(native["speech_pad_ms"], 800)

    def test_vad_rejects_unknown_and_bad_threshold(self):
        with self.assertRaises(VadParameterError):
            normalize_vad_parameters({"unknown": 1})
        with self.assertRaises(VadParameterError):
            normalize_vad_parameters({"threshold": 2})


if __name__ == "__main__":
    unittest.main()
