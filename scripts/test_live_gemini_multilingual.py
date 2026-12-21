#!/usr/bin/env python3
"""Live Gemini EN/SI/TA extraction -> Z3 verification smoke test.

Calls the running EquiRule AI backend:
1. POST /api/extract for an English, a Sinhala, and a Tamil test snippet.
2. POST /api/verify for EN vs SI, EN vs TA, and SI vs TA.
3. Saves the exact raw responses, latencies, and Z3 verdicts to
   data/live_gemini_eval.json.

Notes:
- The Sinhala and Tamil snippets deliberately say "24 or younger" (age <= 24)
  while the English snippet says "below 24" (age < 24). These wording changes
  are SYNTHETIC test inputs, not real errors in any official document.
- Gemini output is recorded exactly as returned. Nothing is edited or patched.
- Requires the backend to run with GEMINI_API_KEY configured.
- Never prints or logs any secret value. Stdout is ASCII-only.

Usage (from the project root):
    python scripts/test_live_gemini_multilingual.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rule_engine.schema import RuleSet, format_condition  # noqa: E402

OUTPUT_PATH = PROJECT_ROOT / "data" / "live_gemini_eval.json"
DEFAULT_BASE = "http://127.0.0.1:8000"

ENGLISH_TEXT = (
    "Applicants must be below 24 years of age. Annual parental income must not "
    "exceed LKR 500,000. Applicants must not have previously received the "
    "Mahapola Scholarship. Applicants must not be employed during the scholarship "
    "period."
)

# SYNTHETIC boundary wording: "24 හෝ ඊට අඩු" means "24 or younger" (age <= 24).
SINHALA_TEXT = (
    "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 හෝ ඊට අඩු විය යුතුය. "
    "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 නොඉක්මවිය යුතුය. "
    "මීට පෙර මහපොළ ශිෂ්‍යත්වය ලබා නොතිබිය යුතුය. "
    "ශිෂ්‍යත්ව කාලය තුළ රැකියාවක නිරත නොවිය යුතුය."
)

# SYNTHETIC boundary wording: "24 அல்லது அதற்குக் குறைவு" means "24 or younger" (age <= 24).
TAMIL_TEXT = (
    "விண்ணப்பதாரர்கள் 24 வயது அல்லது அதற்குக் குறைவாக இருக்க வேண்டும். "
    "பெற்றோரின் ஆண்டு வருமானம் ரூ. 500,000-க்கு மிகாமல் இருக்க வேண்டும். "
    "இதற்கு முன்பு மஹபொல புலமைப்பரிசில் பெற்றிருக்கக் கூடாது. "
    "புலமைப்பரிசில் காலத்தில் வேலையில் இருக்கக் கூடாது."
)

SAMPLES: list[dict[str, str]] = [
    {
        "key": "en",
        "language": "en",
        "version_label": "Mahapola EN (live test)",
        "source_name": "live-test-en.txt",
        "text": ENGLISH_TEXT,
        "input_note": (
            "Synthetic English test snippet based on the four listed Mahapola "
            "conditions: age < 24, income <= 500000, no previous scholarship, "
            "not employed."
        ),
    },
    {
        "key": "si",
        "language": "si",
        "version_label": "Mahapola SI (live test, synthetic boundary)",
        "source_name": "live-test-si.txt",
        "text": SINHALA_TEXT,
        "input_note": (
            "SYNTHETIC TEST INPUT: the age wording means '24 or younger' "
            "(age <= 24). This is a deliberate synthetic boundary change, not a "
            "real error in any official document."
        ),
    },
    {
        "key": "ta",
        "language": "ta",
        "version_label": "Mahapola TA (live test, synthetic boundary)",
        "source_name": "live-test-ta.txt",
        "text": TAMIL_TEXT,
        "input_note": (
            "SYNTHETIC TEST INPUT: the age wording means '24 or younger' "
            "(age <= 24). This is a deliberate synthetic boundary change, not a "
            "real error in any official document."
        ),
    },
]

PAIRS: list[tuple[str, str]] = [("en", "si"), ("en", "ta"), ("si", "ta")]


def _ascii(text: str) -> str:
    """Make dynamic text safe for an ASCII-only console."""
    return text.encode("ascii", "backslashreplace").decode("ascii")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 1)


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:300]
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, dict):
        code = str(detail.get("error", ""))
        message = str(detail.get("message", ""))
        return f"{code}: {message}" if code else message
    return str(detail)[:300]


def _extract_sample(client: httpx.Client, sample: dict[str, str]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        response = client.post(
            "/api/extract",
            json={
                "text": sample["text"],
                "language": sample["language"],
                "version_label": sample["version_label"],
                "version_id": f"live-gemini-{sample['key']}",
            },
        )
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "http_status": None,
            "latency_ms": _elapsed_ms(start),
            "error": f"{type(exc).__name__}: {exc}",
            "result": None,
        }
    latency_ms = _elapsed_ms(start)
    if response.status_code != 200:
        return {
            "ok": False,
            "http_status": response.status_code,
            "latency_ms": latency_ms,
            "error": _error_detail(response),
            "result": None,
        }
    return {
        "ok": True,
        "http_status": 200,
        "latency_ms": latency_ms,
        "error": None,
        "result": response.json(),
    }


def _verify_pair(
    client: httpx.Client,
    source_key: str,
    target_key: str,
    versions: dict[str, Any],
) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        response = client.post(
            "/api/verify",
            json={
                "version_a": versions[source_key],
                "version_b": versions[target_key],
            },
        )
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "http_status": None,
            "latency_ms": _elapsed_ms(start),
            "error": f"{type(exc).__name__}: {exc}",
            "result": None,
        }
    latency_ms = _elapsed_ms(start)
    if response.status_code != 200:
        return {
            "ok": False,
            "http_status": response.status_code,
            "latency_ms": latency_ms,
            "error": _error_detail(response),
            "result": None,
        }
    return {
        "ok": True,
        "http_status": 200,
        "latency_ms": latency_ms,
        "error": None,
        "result": response.json()["verification"],
    }


def main() -> int:
    base = os.environ.get("EQUIRULE_API_BASE", DEFAULT_BASE).rstrip("/")
    print("EquiRule AI - live Gemini EN/SI/TA extraction -> Z3 verification")
    print("=" * 78)
    print("NOTE: Sinhala and Tamil use a SYNTHETIC boundary wording (age <= 24) for")
    print("      this test. They are NOT real errors in any official document.")
    print("      Gemini output is recorded exactly as returned.")
    print()

    timeout = httpx.Timeout(120.0, connect=10.0)
    with httpx.Client(base_url=base, timeout=timeout) as client:
        try:
            health_response = client.get("/api/health")
        except httpx.HTTPError as exc:
            print(
                f"ERROR: cannot reach backend at {base} ({type(exc).__name__}). "
                "Start uvicorn first."
            )
            return 2
        if health_response.status_code != 200:
            print(f"ERROR: /api/health returned HTTP {health_response.status_code}.")
            return 2
        health = health_response.json()
        print(
            f"Backend: {base} | gemini_configured={health.get('gemini_configured')} "
            f"| model={health.get('gemini_model')} "
            f"| bge_m3_available={health.get('bge_m3_available')}"
        )
        if not health.get("gemini_configured"):
            print(
                "ERROR: GEMINI_API_KEY is not configured on the backend. "
                "No live run was made."
            )
            return 2
        print()

        samples_out: dict[str, Any] = {}
        extracted_versions: dict[str, Any] = {}
        for sample in SAMPLES:
            outcome = _extract_sample(client, sample)
            samples_out[sample["key"]] = {
                "label": sample["version_label"],
                "language": sample["language"],
                "source_name": sample["source_name"],
                "input_note": sample["input_note"],
                "text": sample["text"],
                "extraction": outcome,
            }
            if outcome["ok"]:
                result = outcome["result"]
                version = result["version"]
                extracted_versions[sample["key"]] = version
                rule_set = version["rule_set"]
                parsed = RuleSet.model_validate(rule_set)
                rules = [format_condition(rule) for rule in parsed.rules]
                exceptions = [format_condition(rule) for rule in parsed.exceptions]
                fields = sorted(parsed.fields.keys())
                print(
                    f"[extract {sample['key']}] ok latency_ms={outcome['latency_ms']} "
                    f"rules={len(rules)} fields={','.join(fields) or '-'}"
                )
                for rule_text in rules:
                    print(f"    rule: {_ascii(rule_text)}")
                for exception_text in exceptions:
                    print(f"    exception: {_ascii(exception_text)}")
                for note in result.get("notes", []):
                    print(f"    note: {_ascii(str(note))}")
            else:
                print(
                    f"[extract {sample['key']}] FAILED "
                    f"http_status={outcome['http_status']} "
                    f"latency_ms={outcome['latency_ms']} "
                    f"error={_ascii(str(outcome['error']))}"
                )
            print()

        verification_out: dict[str, Any] = {}
        for source_key, target_key in PAIRS:
            pair_key = f"{source_key}_vs_{target_key}"
            if source_key not in extracted_versions or target_key not in extracted_versions:
                verification_out[pair_key] = {
                    "ok": False,
                    "http_status": None,
                    "latency_ms": None,
                    "error": "Skipped: one or both extractions failed.",
                    "result": None,
                }
                print(f"[verify {pair_key}] skipped (missing extraction)")
                continue

            outcome = _verify_pair(client, source_key, target_key, extracted_versions)
            verification_out[pair_key] = outcome
            if outcome["ok"]:
                verification = outcome["result"]
                print(
                    f"[verify {pair_key}] status={verification['status']} "
                    f"A&!B={verification['a_not_b_solver']} "
                    f"B&!A={verification['b_not_a_solver']} "
                    f"missing_in_b={verification['missing_in_b']} "
                    f"extra_in_b={verification['extra_in_b']}"
                )
                for counterexample in verification.get("counterexamples", []):
                    witness = ", ".join(
                        f"{name}={value}"
                        for name, value in counterexample["witness"].items()
                    )
                    print(
                        f"    witness [{counterexample['direction']}]: "
                        f"{_ascii(witness)}"
                    )
                for note in verification.get("notes", []):
                    print(f"    note: {_ascii(str(note))}")
            else:
                print(
                    f"[verify {pair_key}] FAILED "
                    f"http_status={outcome['http_status']} "
                    f"error={_ascii(str(outcome['error']))}"
                )
        print()

    payload = {
        "experiment_id": "live-gemini-multilingual-eval",
        "generated_at": _utc_now_iso(),
        "backend_base": base,
        "metadata": {
            "purpose": (
                "Live Gemini extraction of English, Sinhala and Tamil policy "
                "snippets into Rule IR, followed by Z3 equivalence verification "
                "through the running EquiRule AI backend."
            ),
            "synthetic_notice": (
                "SYNTHETIC TEST INPUTS: The Sinhala age wording "
                "'අවුරුදු 24 හෝ ඊට අඩු' (age <= 24) and the Tamil age wording "
                "'24 வயது அல்லது அதற்குக் குறைவாக' (age <= 24) are deliberate "
                "SYNTHETIC boundary changes created for this test. They are NOT "
                "real clauses, errors, or amendments in any official Sri Lanka "
                "Law College document. The English snippet is also a synthetic "
                "test text based on the four listed Mahapola conditions."
            ),
            "grounding_notice": (
                "All extracted rules, evidence, latencies and Z3 results were "
                "recorded directly from live backend responses. Gemini output "
                "was not edited, repaired, or manually patched."
            ),
            "latency_note": (
                "latency_ms is measured on the client around one HTTP request "
                "and rounded to 0.1 ms."
            ),
            "disclaimer": (
                "Decision support only; not legal advice. Synthetic test inputs "
                "are labeled."
            ),
        },
        "health": {
            key: health.get(key)
            for key in (
                "status",
                "z3_version",
                "gemini_configured",
                "gemini_model",
                "bge_m3_available",
            )
        },
        "samples": samples_out,
        "verification": verification_out,
    }
    OUTPUT_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Results saved to: {OUTPUT_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
