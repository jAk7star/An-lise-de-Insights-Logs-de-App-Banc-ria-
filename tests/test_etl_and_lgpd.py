"""Unit tests for ETL data quality, mojibake repair, Excel dates, and LGPD PII redaction."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.etl import load_and_clean_logs, normalize_timestamp, redact_pii_lgpd, repair_mojibake
from src.schemas import BankingLogRecord


def test_repair_mojibake_fixes_utf8_latin1_corruption() -> None:
    repaired, changed = repair_mojibake("Pix ficou processando e nÃ£o confirmou.")
    assert changed is True
    assert repaired == "Pix ficou processando e não confirmou."

    clean, changed_clean = repair_mojibake("Operação concluída com sucesso.")
    assert changed_clean is False
    assert clean == "Operação concluída com sucesso."


def test_redact_pii_lgpd_masks_sensitive_entities() -> None:
    raw = (
        "Cliente CPF 123.456.789-00, e-mail maria.silva@banco.com.br, "
        "telefone (11) 98765-4321, agência 1234 conta 56789-0."
    )
    sanitized, count = redact_pii_lgpd(raw)
    assert count == 4
    assert "123.456.789-00" not in sanitized
    assert "maria.silva@banco.com.br" not in sanitized
    assert "98765-4321" not in sanitized
    assert "56789-0" not in sanitized
    assert "[CPF_REDACTED]" in sanitized
    assert "[EMAIL_REDACTED]" in sanitized
    assert "[PHONE_REDACTED]" in sanitized
    assert "[ACCOUNT_REDACTED]" in sanitized


def test_normalize_timestamp_handles_excel_serial_and_iso() -> None:
    dt_serial = normalize_timestamp(46144.5)
    assert dt_serial.tzinfo == timezone.utc
    assert dt_serial.year == 2026
    assert dt_serial.hour == 12

    dt_iso = normalize_timestamp("2026-05-01T10:30:00")
    assert dt_iso == datetime(2026, 5, 1, 10, 30, 0, tzinfo=timezone.utc)


def test_schema_rejects_negative_latency_and_invalid_ticket_id() -> None:
    with pytest.raises(ValidationError):
        BankingLogRecord(
            ticket_id="BAD-ID",
            timestamp=datetime(2026, 5, 1, tzinfo=timezone.utc),
            api_latency_ms=100.0,
            transaction_status="SUCCESS",
            service_affected="Pix",
            datacenter="DC_SP",
        )

    with pytest.raises(ValidationError):
        BankingLogRecord(
            ticket_id="TCK-000001",
            timestamp=datetime(2026, 5, 1, tzinfo=timezone.utc),
            api_latency_ms=-10.0,
            transaction_status="SUCCESS",
            service_affected="Pix",
            datacenter="DC_SP",
        )


def test_load_and_clean_raw_excel_dataset() -> None:
    records, report = load_and_clean_logs()
    assert report.valid_records == 1200
    assert report.empty_rows_dropped == 2
    assert report.duplicate_ticket_ids == 0
    assert report.mojibake_repaired_count == 1014
    assert report.missing_feedback_count == 36
    assert len(records) == 1200
    # Verify no mojibake remains in any cleaned feedback
    assert all(
        "Ã" not in (rec.customer_feedback or "")
        for rec in records
    )
