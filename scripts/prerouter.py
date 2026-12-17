#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
prerouter — Complexity-aware tiered router over System 1 (/v1/systemone).

Architecture:
  - Layer 1 (0 ms, heuristic): deterministic complexity analyzer for trivial acks and clearly deep tasks.
  - Layer 2 (CPU, <50 ms): queries ModernBERT FastDecision daemon (/v1/systemone) for ambiguous tasks.
  - Safe Fail-Open: distinguishes `ClassifierMissingTierError` from `TransportError` and
    always emits explicit `provider` + `is_fallback` signals.
"""

from __future__ import annotations

import http.client
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_DAEMON_URL = "http://127.0.0.1:11436/v1/systemone"
DEFAULT_THRESHOLD = 0.5
MAX_RESPONSE_BYTES = 65536

_DEEP_KEYWORDS = (
    "架構",
    "重構",
    "安全審計",
    "對抗審查",
    "refactor",
    "benchmark",
    "migration",
    "root cause",
    "sql",
    "traceback",
)

_TECH_HINTS = (
    "code",
    "bug",
    "debug",
    "error",
    "api",
    "http",
    "git",
    "docker",
    "python",
    "幫我",
    "如何",
    "為什麼",
    "程式",
    "修正",
)


class ClassifierMissingTierError(Exception):
    """Raised when the classifier responded but omitted a valid tier/score value."""


class TransportError(Exception):
    """Raised when network/HTTP/JSON transport to the classifier daemon fails."""


def _matches_keyword(kw: str, lower: str) -> bool:
    """Use word boundaries for ASCII tokens to prevent substring false positives (e.g. 'git' in 'digital')."""
    if kw.isascii():
        return bool(re.search(rf"\b{re.escape(kw)}\b", lower))
    return kw in lower


def _analyze_complexity(message: str) -> tuple[str | None, float, str]:
    """Deterministic Layer 1 analyzer: return (route, score, reason) or (None, 0.0, 'ambiguous')."""
    text = (message or "").strip()
    if not text:
        return "fast", 0.0, "heuristic_empty"

    lower = text.lower()

    if "```" in text or len(text) >= 300 or any(_matches_keyword(kw, lower) for kw in _DEEP_KEYWORDS):
        return "deep", 0.9, "heuristic_complex"

    has_question = ("?" in text) or ("？" in text)
    has_tech = any(_matches_keyword(kw, lower) for kw in _TECH_HINTS)
    if len(text) <= 12 and not has_question and not has_tech:
        return "fast", 0.1, "heuristic_short"

    return None, 0.0, "ambiguous"


def _query_system_one(message: str, daemon_url: str, timeout: float) -> dict[str, Any]:
    """Call Layer 2 System 1 daemon and validate the numeric tier score."""
    parsed = urllib.parse.urlsplit(daemon_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise TransportError(f"不支援的 daemon_url 協定或格式: {daemon_url!r}")

    body = json.dumps(
        {
            "type": "score",
            "prompt": message,
            "context": "判斷這則訊息需要多少深度推理",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        daemon_url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise TransportError(f"分類器回應超過上限 ({MAX_RESPONSE_BYTES} bytes)")
        payload = json.loads(raw.decode("utf-8"))
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise TransportError(str(exc)) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("decision"), dict):
        raise ClassifierMissingTierError("回應缺少 decision 物件")

    decision = payload["decision"]
    raw_val = decision.get("value")
    if raw_val is None or isinstance(raw_val, bool):
        raise ClassifierMissingTierError("分類器未回傳有效的 tier 分數 (value 為空)")

    try:
        score = float(raw_val)
    except (TypeError, ValueError) as exc:
        raise ClassifierMissingTierError(f"分類器回傳非數值分數: {raw_val!r}") from exc

    if not (0.0 <= score <= 1.0):
        raise ClassifierMissingTierError(f"分類器分數超出 [0, 1] 範圍: {score}")

    return {
        "score": score,
        "latency_ms": decision.get("latency_ms"),
        "engine": decision.get("engine"),
    }


def route(
    message: str,
    *,
    daemon_url: str = DEFAULT_DAEMON_URL,
    threshold: float = DEFAULT_THRESHOLD,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Route a message through Layer 1 complexity heuristic and Layer 2 System 1."""
    l1_route, l1_score, l1_reason = _analyze_complexity(message)
    if l1_route is not None:
        return {
            "route": l1_route,
            "provider": "heuristic",
            "is_fallback": False,
            "score": round(l1_score, 3),
            "threshold": threshold,
            "latency_ms": 0.0,
            "engine": "complexity-heuristic-v1",
            "reason": l1_reason,
            "error_type": None,
            "error": None,
        }

    try:
        res = _query_system_one(message, daemon_url=daemon_url, timeout=timeout)
        score = res["score"]
        return {
            "route": "deep" if score >= threshold else "fast",
            "provider": "fast_decision",
            "is_fallback": False,
            "score": round(score, 3),
            "threshold": threshold,
            "latency_ms": res["latency_ms"],
            "engine": res["engine"],
            "reason": "system1_score",
            "error_type": None,
            "error": None,
        }
    except ClassifierMissingTierError as exc:
        return {
            "route": "deep",
            "provider": "fallback",
            "is_fallback": True,
            "score": None,
            "threshold": threshold,
            "latency_ms": None,
            "engine": "fallback",
            "reason": "classifier_missing_tier",
            "error_type": "classifier_missing_tier",
            "error": str(exc),
        }
    except TransportError as exc:
        return {
            "route": "deep",
            "provider": "fallback",
            "is_fallback": True,
            "score": None,
            "threshold": threshold,
            "latency_ms": None,
            "engine": "fallback",
            "reason": "transport_error",
            "error_type": "transport_error",
            "error": str(exc),
        }


if __name__ == "__main__":
    if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    msg = " ".join(sys.argv[1:]) or "你好"
    print(json.dumps(route(msg), ensure_ascii=False))
