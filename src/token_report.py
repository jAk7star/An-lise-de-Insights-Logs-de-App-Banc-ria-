"""Mede a redução de payload entre logs higienizados completos e o resumo SRE enviado ao LLM."""

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLEAN_LOGS = ROOT / "data" / "processed" / "banking_logs_clean.json"
SRE_SUMMARY = ROOT / "data" / "processed" / "sre_metrics_summary.json"


def _stats(text: str) -> dict:
    raw_bytes = len(text.encode("utf-8"))
    chars = len(text)
    approx_tokens = math.ceil(chars / 4)
    return {
        "bytes": raw_bytes,
        "chars": chars,
        "approx_tokens_chars_div_4": approx_tokens,
    }


def measure_payload_reduction(
    clean_path: Path = CLEAN_LOGS,
    summary_path: Path = SRE_SUMMARY,
) -> dict:
    clean_text = clean_path.read_text(encoding="utf-8")
    summary_text = summary_path.read_text(encoding="utf-8")
    clean_stats = _stats(clean_text)
    summary_stats = _stats(summary_text)

    byte_reduction = (1 - summary_stats["bytes"] / clean_stats["bytes"]) * 100
    token_reduction = (
        1 - summary_stats["approx_tokens_chars_div_4"] / clean_stats["approx_tokens_chars_div_4"]
    ) * 100

    return {
        "method": "exact UTF-8 byte/char count + heuristic approx tokens (ceil(chars / 4))",
        "full_clean_logs": clean_stats,
        "sre_metrics_summary": summary_stats,
        "byte_reduction_pct": round(byte_reduction, 2),
        "approx_token_reduction_pct": round(token_reduction, 2),
    }


if __name__ == "__main__":
    print(json.dumps(measure_payload_reduction(), indent=2, ensure_ascii=False))
