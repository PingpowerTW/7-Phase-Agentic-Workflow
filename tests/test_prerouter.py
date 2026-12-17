"""Deterministic unit tests for scripts/prerouter.py."""

from __future__ import annotations

import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import prerouter  # noqa: E402


class _FakeResp:
    """Reusable mock HTTP response supporting bounded reads."""

    def __init__(self, body: dict | bytes):
        self._raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._raw
        return self._raw[:n]


class TestPreRouter(unittest.TestCase):
    def test_layer1_heuristics_bypass_http(self) -> None:
        with patch("prerouter.urllib.request.urlopen") as mock_open:
            short_res = prerouter.route("你好")
            self.assertEqual(short_res["route"], "fast")
            self.assertEqual(short_res["provider"], "heuristic")
            self.assertFalse(short_res["is_fallback"])
            self.assertIsNone(short_res["error_type"])

            for empty_msg in ("", "   "):
                empty_res = prerouter.route(empty_msg)
                self.assertEqual(empty_res["route"], "fast")
                self.assertEqual(empty_res["provider"], "heuristic")
                self.assertEqual(empty_res["reason"], "heuristic_empty")
                self.assertFalse(empty_res["is_fallback"])

            for non_tech_word in ("digital", "capital"):
                wb_res = prerouter.route(non_tech_word)
                self.assertEqual(wb_res["route"], "fast")
                self.assertEqual(wb_res["provider"], "heuristic")
                self.assertEqual(wb_res["reason"], "heuristic_short")

            deep_res = prerouter.route("請幫我做一個系統架構重構並審查 SQL 安全")
            self.assertEqual(deep_res["route"], "deep")
            self.assertEqual(deep_res["provider"], "heuristic")
            self.assertFalse(deep_res["is_fallback"])

            long_res = prerouter.route("x" * 350)
            self.assertEqual(long_res["route"], "deep")
            self.assertEqual(long_res["provider"], "heuristic")
            mock_open.assert_not_called()

        for tech_msg in ("debug it", "git log"):
            with patch(
                "prerouter.urllib.request.urlopen",
                return_value=_FakeResp({"decision": {"value": 0.3, "latency_ms": 10.0, "engine": "laya-modernbert"}}),
            ) as mock_tech_open:
                res = prerouter.route(tech_msg)
                mock_tech_open.assert_called_once()
                self.assertEqual(res["provider"], "fast_decision")

    def test_layer2_mocked_fast_and_deep(self) -> None:
        ambiguous_msg = "請問今天的專案進度有什麼需要補充說明的地方嗎？"

        with patch(
            "prerouter.urllib.request.urlopen",
            return_value=_FakeResp({"decision": {"value": 0.2, "latency_ms": 12.5, "engine": "laya-modernbert"}}),
        ):
            res_fast = prerouter.route(ambiguous_msg)
            self.assertEqual(res_fast["route"], "fast")
            self.assertEqual(res_fast["provider"], "fast_decision")
            self.assertFalse(res_fast["is_fallback"])
            self.assertEqual(res_fast["score"], 0.2)

        with patch(
            "prerouter.urllib.request.urlopen",
            return_value=_FakeResp({"decision": {"value": 0.85, "latency_ms": 15.0, "engine": "laya-modernbert"}}),
        ):
            res_deep = prerouter.route(ambiguous_msg)
            self.assertEqual(res_deep["route"], "deep")
            self.assertEqual(res_deep["provider"], "fast_decision")
            self.assertFalse(res_deep["is_fallback"])
            self.assertEqual(res_deep["score"], 0.85)

    def test_classifier_missing_tier_vs_transport_error(self) -> None:
        ambiguous_msg = "請問今天的專案進度有什麼需要補充說明的地方嗎？"

        for bad_val in (None, True, 1.5, "nan"):
            with patch(
                "prerouter.urllib.request.urlopen",
                return_value=_FakeResp({"decision": {"value": bad_val, "engine": "laya-modernbert"}}),
            ):
                res_missing = prerouter.route(ambiguous_msg)
                self.assertEqual(res_missing["route"], "deep")
                self.assertEqual(res_missing["provider"], "fallback")
                self.assertTrue(res_missing["is_fallback"])
                self.assertEqual(res_missing["error_type"], "classifier_missing_tier")

        with patch(
            "prerouter.urllib.request.urlopen",
            side_effect=urllib.error.URLError("connection refused"),
        ):
            res_net = prerouter.route(ambiguous_msg)
            self.assertEqual(res_net["route"], "deep")
            self.assertEqual(res_net["provider"], "fallback")
            self.assertTrue(res_net["is_fallback"])
            self.assertEqual(res_net["error_type"], "transport_error")

    def test_transport_guards_scheme_size_and_utf8(self) -> None:
        ambiguous_msg = "請問今天的專案進度有什麼需要補充說明的地方嗎？"

        with patch("prerouter.urllib.request.urlopen") as mock_open:
            res_scheme = prerouter.route(ambiguous_msg, daemon_url="file:///etc/passwd")
            self.assertEqual(res_scheme["route"], "deep")
            self.assertEqual(res_scheme["provider"], "fallback")
            self.assertTrue(res_scheme["is_fallback"])
            self.assertEqual(res_scheme["error_type"], "transport_error")
            mock_open.assert_not_called()

        with patch(
            "prerouter.urllib.request.urlopen",
            return_value=_FakeResp(b"a" * (prerouter.MAX_RESPONSE_BYTES + 1)),
        ):
            res_big = prerouter.route(ambiguous_msg)
            self.assertEqual(res_big["route"], "deep")
            self.assertTrue(res_big["is_fallback"])
            self.assertEqual(res_big["error_type"], "transport_error")

        with patch(
            "prerouter.urllib.request.urlopen",
            return_value=_FakeResp(b"\xff\xfe"),
        ):
            res_utf8 = prerouter.route(ambiguous_msg)
            self.assertEqual(res_utf8["route"], "deep")
            self.assertTrue(res_utf8["is_fallback"])
            self.assertEqual(res_utf8["error_type"], "transport_error")


if __name__ == "__main__":
    unittest.main()
