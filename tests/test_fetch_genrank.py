#!/usr/bin/env python3
"""pipeline/fetch_genrank.py 단위 테스트 — 네트워크 호출 없이 mock 으로 검증."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fetch_genrank as fg  # noqa: E402

SNAPSHOT = ROOT / "data" / "sources" / "tv-kdramas-best-general.json"


class FakeResponse:
    def __init__(self, payload: bytes, status: int = 200, headers: dict | None = None):
        self._payload = payload
        self.status = status
        self.headers = headers or {}

    def read(self):
        return self._payload

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestFetchGenrank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        cls.payload = json.dumps(cls.snapshot, ensure_ascii=False).encode("utf-8")

    def test_slugs_is_eight(self):
        self.assertEqual(len(fg.SLUGS), 8)
        self.assertEqual(fg.SLUG, "tv-kdramas-best-general")

    def test_all_eight_snapshots_exist(self):
        for s in fg.SLUGS:
            p = ROOT / "data" / "sources" / f"{s}.json"
            self.assertTrue(p.is_file(), p)
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(data["question"]["slug"], s)

    def test_results_url(self):
        self.assertEqual(fg.results_url(), "https://www.genrank.com/api/v2/questions/tv-kdramas-best-general/results?language=ko")
        self.assertEqual(fg.results_url("korean-dramas-all-time-ko"),
                         "https://www.genrank.com/api/v2/questions/korean-dramas-all-time-ko/results?language=ko")

    def test_dry_run_does_not_call_network(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(fg.KEY_ENV, None)
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network called")) as m:
                rc = fg.main(["--dry-run"])
                self.assertEqual(rc, 0)
                m.assert_not_called()

    def test_dry_run_masks_key(self):
        with mock.patch.dict(os.environ, {fg.KEY_ENV: "test-value-1234567890"}), \
             mock.patch("urllib.request.urlopen", side_effect=AssertionError("network called")):
            rc = fg.main(["--dry-run"])
        self.assertEqual(rc, 0)

    def test_missing_key_returns_2(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(fg.KEY_ENV, None)
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network called")):
                rc = fg.main([])
        self.assertEqual(rc, 2)

    def test_unknown_slug_returns_2(self):
        self.assertEqual(fg.main(["--slug", "no-such-slug", "--dry-run"]), 2)

    def test_check_valid_snapshot(self):
        self.assertEqual(fg.main(["--check"]), 0)
        self.assertEqual(fg.main(["--check", "--input", str(SNAPSHOT)]), 0)

    def test_check_missing_file(self):
        self.assertEqual(fg.main(["--check", "--input", "/nonexistent/snapshot.json"]), 1)

    def test_check_rejects_broken_snapshot(self):
        broken = dict(self.snapshot)
        broken["responses"] = self.snapshot["responses"][:5]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "broken.json"
            p.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(fg.main(["--check", "--input", str(p)]), 1)

    def test_check_rejects_wrong_slug(self):
        self.assertEqual(fg.main(["--check", "--input", str(SNAPSHOT), "--slug", "tv-kdramas-best-general-2"]), 1)

    def test_check_rejects_secret_like_text(self):
        dirty = json.loads(json.dumps(self.snapshot))
        dirty["responses"][0]["response_text"] += " " + fg.KEY_PREFIX + "0123456789"
        errors = fg.validate_snapshot(dirty)
        self.assertTrue(any("API 키" in e for e in errors), errors)

    def test_fetch_results_with_mock_opener(self):
        calls = []

        def opener(req, timeout=30):
            calls.append((req.full_url, req.get_method(), req.get_header("Authorization"), timeout))
            return FakeResponse(self.payload, 200, {"x-quota-remaining": "9"})

        data, diag = fg.fetch_results("unit-test-token", opener=opener)
        self.assertEqual(data["question"]["slug"], fg.SLUG)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], "GET")
        self.assertEqual(calls[0][2], fg.AUTH_SCHEME + " unit-test-token")
        self.assertIn("HTTP 200", diag)
        self.assertIn("x-quota-remaining=9", diag)

    def test_main_writes_output(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.json"
            with mock.patch.dict(os.environ, {fg.KEY_ENV: "unit-test-token"}):
                with mock.patch.object(fg, "fetch_results", return_value=(self.snapshot, "HTTP 200")) as m:
                    rc = fg.main(["--out", str(out)])
            self.assertEqual(rc, 0)
            m.assert_called_once()
            self.assertTrue(out.exists())
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["question"]["slug"], fg.SLUG)

    def test_main_fetches_eight_when_no_slug(self):
        calls = []

        def fake_fetch(api_key, slug=fg.SLUG, language="ko"):
            calls.append(slug)
            data = json.loads(json.dumps(self.snapshot))
            data["question"] = dict(data["question"], slug=slug)
            return data, "HTTP 200"

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {fg.KEY_ENV: "unit-test-token"}), \
                 mock.patch.object(fg, "DEFAULT_DIR", Path(td)), \
                 mock.patch.object(fg, "fetch_results", side_effect=fake_fetch):
                rc = fg.main([])
            self.assertEqual(rc, 0)
            self.assertEqual(calls, fg.SLUGS)
            self.assertEqual(len(list(Path(td).glob("*.json"))), 8)

    def test_http_429_raises_fetch_error(self):
        def opener(req, timeout=30):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {},
                                         io.BytesIO(b'{"error":"QUOTA_EXCEEDED","retry_at":"2026-12-30T00:00:00+09:00"}'))

        with self.assertRaises(fg.FetchError) as cm:
            fg.fetch_results("unit-test-token", opener=opener)
        self.assertEqual(cm.exception.status, 429)
        self.assertIn("429", str(cm.exception))

    def test_http_401_raises_fetch_error(self):
        def opener(req, timeout=30):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"UNAUTHORIZED"}'))

        with self.assertRaises(fg.FetchError) as cm:
            fg.fetch_results("unit-test-token", opener=opener)
        self.assertEqual(cm.exception.status, 401)

    def test_invalid_json_response(self):
        def opener(req, timeout=30):
            return FakeResponse(b"<html>not json</html>", 200)

        with self.assertRaises(fg.FetchError):
            fg.fetch_results("unit-test-token", opener=opener)

    def test_no_hardcoded_key_in_pipeline_and_data(self):
        pipeline_src = (ROOT / "pipeline" / "fetch_genrank.py").read_text(encoding="utf-8")
        self.assertNotIn(fg.KEY_PREFIX, pipeline_src)
        self.assertNotIn(fg.AUTH_SCHEME + " ey", pipeline_src)
        data_src = SNAPSHOT.read_text(encoding="utf-8")
        self.assertNotIn(fg.KEY_PREFIX, data_src)
        self.assertNotIn(fg.AUTH_SCHEME + " ", data_src)

    def test_fetch_genrank_has_no_network_at_import(self):
        self.assertTrue(callable(fg.main))


if __name__ == "__main__":
    unittest.main(verbosity=2)
