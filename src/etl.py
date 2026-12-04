"""ETL, Mojibake Repair, Excel Date Normalization, and LGPD PII Redaction."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from openpyxl import load_workbook

from src.schemas import BankingLogRecord, DataQualityReport

DEFAULT_RAW_XLSX = Path(__file__).resolve().parent.parent / "data" / "raw" / "banco_logs_simulados_1200.xlsx"
DEFAULT_CLEAN_JSON = Path(__file__).resolve().parent.parent / "data" / "processed" / "banking_logs_clean.json"

EXCEL_EPOCH = datetime(1899, 12, 30, tzinfo=timezone.utc)

# Deterministic LGPD PII patterns (Zero-Exposure guardrail before any LLM processing)
PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("CPF", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), "[CPF_REDACTED]"),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL_REDACTED]"),
    ("PHONE", re.compile(r"\b(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)(?:9?\d{4}-?\d{4})\b"), "[PHONE_REDACTED]"),
    ("ACCOUNT", re.compile(r"\b(?:ag[êe]ncia|ag\.?)\s*\d{4}[-/\s]*(?:conta|c/c|cc)?\s*\d{4,10}-?\d?\b", re.IGNORECASE), "[ACCOUNT_REDACTED]"),
    ("CARD", re.compile(r"\b(?:\d{4}[\s-]?){3}\d{4}\b"), "[CARD_REDACTED]"),
]


def repair_mojibake(text: str) -> tuple[str, bool]:
    """Repair common UTF-8-decoded-as-Latin-1 mojibake (e.g. 'nÃ£o' -> 'não')."""
    if "Ã" not in text and "Â" not in text:
        return text, False
    try:
        repaired = text.encode("latin-1").decode("utf-8")
        if repaired != text:
            return repaired, True
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return text, False


def redact_pii_lgpd(text: str) -> tuple[str, int]:
    """Mask sensitive personal data (CPF, email, phone, account, card) for LGPD compliance."""
    redactions = 0
    sanitized = text
    for _, pattern, replacement in PII_PATTERNS:
        sanitized, count = pattern.subn(replacement, sanitized)
        redactions += count
    return sanitized, redactions


def normalize_timestamp(raw_value: Any) -> datetime:
    """Convert Excel datetime or numeric serial date into a UTC-aware datetime."""
    if isinstance(raw_value, datetime):
        return raw_value if raw_value.tzinfo else raw_value.replace(tzinfo=timezone.utc)
    if isinstance(raw_value, (int, float)):
        return EXCEL_EPOCH + timedelta(days=float(raw_value))
    if isinstance(raw_value, str):
        cleaned = raw_value.strip()
        try:
            return EXCEL_EPOCH + timedelta(days=float(cleaned))
        except ValueError:
            parsed = datetime.fromisoformat(cleaned)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported timestamp value: {raw_value!r}")


def load_and_clean_logs(
    xlsx_path: Path | str = DEFAULT_RAW_XLSX,
) -> tuple[list[BankingLogRecord], DataQualityReport]:
    """Ingest raw Excel logs, repair mojibake, redact PII, and validate via Pydantic v2."""
    wb = load_workbook(filename=xlsx_path, read_only=True, data_only=True)
    ws = wb.active

    rows_iter = ws.iter_rows(values_only=True)
    headers = [str(h).strip() if h is not None else "" for h in next(rows_iter)]

    raw_rows_read = 0
    empty_rows_dropped = 0
    mojibake_repaired_count = 0
    pii_redactions_applied = 0
    missing_feedback_count = 0
    seen_ticket_ids: set[str] = set()
    duplicate_ticket_ids = 0
    records: list[BankingLogRecord] = []

    for row in rows_iter:
        raw_rows_read += 1
        if all(cell is None or str(cell).strip() == "" for cell in row):
            empty_rows_dropped += 1
            continue

        row_dict = dict(zip(headers, row))
        raw_feedback = row_dict.get("customer_feedback")
        feedback: Optional[str] = None

        if raw_feedback is None or str(raw_feedback).strip() == "":
            missing_feedback_count += 1
        else:
            feedback_str, was_repaired = repair_mojibake(str(raw_feedback).strip())
            if was_repaired:
                mojibake_repaired_count += 1
            feedback_str, redactions = redact_pii_lgpd(feedback_str)
            pii_redactions_applied += redactions
            feedback = feedback_str

        raw_error = row_dict.get("error_code")
        error_code = str(raw_error).strip() if raw_error is not None and str(raw_error).strip() else None

        record = BankingLogRecord(
            ticket_id=str(row_dict["ticket_id"]).strip(),
            timestamp=normalize_timestamp(row_dict["timestamp"]),
            customer_feedback=feedback,
            api_latency_ms=float(row_dict["api_latency_ms"]),
            transaction_status=str(row_dict["transaction_status"]).strip(),  # type: ignore[arg-type]
            service_affected=str(row_dict["service_affected"]).strip(),  # type: ignore[arg-type]
            error_code=error_code,
            datacenter=str(row_dict["datacenter"]).strip(),  # type: ignore[arg-type]
        )

        if record.ticket_id in seen_ticket_ids:
            duplicate_ticket_ids += 1
        seen_ticket_ids.add(record.ticket_id)
        records.append(record)

    wb.close()

    valid_count = len(records)
    quality_report = DataQualityReport(
        raw_rows_read=raw_rows_read,
        empty_rows_dropped=empty_rows_dropped,
        valid_records=valid_count,
        duplicate_ticket_ids=duplicate_ticket_ids,
        missing_feedback_count=missing_feedback_count,
        missing_feedback_pct=round((missing_feedback_count / valid_count) * 100, 2) if valid_count else 0.0,
        mojibake_repaired_count=mojibake_repaired_count,
        pii_redactions_applied=pii_redactions_applied,
    )
    return records, quality_report


def save_clean_logs(
    records: list[BankingLogRecord],
    output_path: Path | str = DEFAULT_CLEAN_JSON,
) -> Path:
    """Persist normalized, LGPD-safe log records to JSON."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [rec.model_dump(mode="json") for rec in records]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
