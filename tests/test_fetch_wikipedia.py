#!/usr/bin/env python3
"""pipeline/fetch_wikipedia.py 분량 파서 회귀 테스트 — 네트워크 호출 없음."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_wikipedia as fw  # noqa: E402


class TestParseRuntime(unittest.TestCase):
    def test_per_episode_explicit(self):
        # ‘70분 (1회당 35분)’은 합산 표기 — 회당 35분으로 읽어야 한다
        for raw in ("70분 (1회당 35분)",
                    "1시간 10분(1회당 35분)",
                    "1시간 10분 (1회당 35분 / 2회 연속방송)",
                    "70분 (UHD 재방송 1회당 35분)"):
            with self.subTest(raw=raw):
                rt = fw.parse_runtime(raw)
                self.assertEqual(rt["runtime_min"], 35)
                self.assertEqual((rt["lo"], rt["hi"]), (35, 35))

    def test_range_midpoint_all_formats(self):
        cases = {
            "44~72분": (58, 44, 72),
            "80분 ~ 113분": (96, 80, 113),
            "1시간 10분~1시간 50분": (90, 70, 110),
            "90분 ~ 110분": (100, 90, 110),
            "60분~90분": (75, 60, 90),
            "32~76분": (54, 32, 76),
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                rt = fw.parse_runtime(raw)
                self.assertEqual((rt["runtime_min"], rt["lo"], rt["hi"]), expected)

    def test_existing_formats_unchanged(self):
        self.assertEqual(fw.parse_runtime("1시간 20분")["runtime_min"], 80)
        self.assertEqual(fw.parse_runtime("1시간")["runtime_min"], 60)
        self.assertEqual(fw.parse_runtime("70분")["runtime_min"], 70)
        # ‘2회 분량’ 합산 환산 유지
        self.assertEqual(fw.parse_runtime("2시간 40분 (2회 분량)")["runtime_min"], 80)
        self.assertIsNone(fw.parse_runtime("")["runtime_min"])
        self.assertIsNone(fw.parse_runtime("미정")["runtime_min"])

    def test_trailing_explanation_range_not_used(self):
        # 본 분량 뒤 설명 문장 속 범위를 본 분량으로 오인하지 않는다
        raw = "약 65분KBS 누리집의 다시보기에 실린 1회~41회 영상의 재생 시간(약 64분~69분)을 기준으로 적었다."
        self.assertEqual(fw.parse_runtime(raw)["runtime_min"], 65)


if __name__ == "__main__":
    unittest.main(verbosity=2)
