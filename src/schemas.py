"""Pydantic v2 data contracts for Banking Logs, Data Quality, SRE Metrics, and LLM Diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field

TransactionStatus = Literal["SUCCESS", "FAILED", "TIMEOUT", "PENDING"]
ServiceName = Literal["Pix", "ConsultaSaldo", "API_Core", "Chatbot", "API_Auth"]
DatacenterName = Literal["DC_SP", "DC_RJ", "DC_MG"]
SeverityLevel = Literal["CRITICAL", "DEGRADED", "UNSATISFACTORY", "UNSTABLE", "HEALTHY"]


class BankingLogRecord(BaseModel):
    """Validated, normalized, and LGPD-safe banking application log event."""

    ticket_id: str = Field(..., pattern=r"^TCK-\d{6}$")
    timestamp: datetime
    customer_feedback: Optional[str] = None
    api_latency_ms: float = Field(..., ge=0.0)
    transaction_status: TransactionStatus
    service_affected: ServiceName
    error_code: Optional[str] = None
    datacenter: DatacenterName


class DataQualityReport(BaseModel):
    """Audit metrics produced during raw Excel ingestion and normalization."""

    raw_rows_read: int
    empty_rows_dropped: int
    valid_records: int
    duplicate_ticket_ids: int
    missing_feedback_count: int
    missing_feedback_pct: float
    mojibake_repaired_count: int
    pii_redactions_applied: int


class LatencyStats(BaseModel):
    """Deterministic latency distribution in milliseconds."""

    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float


class ServiceMetrics(BaseModel):
    """Aggregated SRE reliability metrics per banking service."""

    service_affected: ServiceName
    total_events: int
    success_count: int
    failed_count: int
    timeout_count: int
    pending_count: int
    non_success_rate_pct: float
    latency: LatencyStats
    top_error_codes: dict[str, int]


class DatacenterMetrics(BaseModel):
    """Aggregated SRE reliability metrics per datacenter."""

    datacenter: DatacenterName
    total_events: int
    non_success_rate_pct: float
    latency: LatencyStats


class IncidentSample(BaseModel):
    """Anonymized, traceable incident evidence record for LLM grounding."""

    ticket_id: str
    service_affected: ServiceName
    transaction_status: TransactionStatus
    error_code: Optional[str]
    datacenter: DatacenterName
    api_latency_ms: float
    customer_feedback: Optional[str]


class SREMetricsSummary(BaseModel):
    """Single source of truth (deterministic grounding payload) for diagnostic generation."""

    total_events: int
    overall_non_success_rate_pct: float
    overall_latency: LatencyStats
    status_distribution: dict[str, int]
    data_quality: DataQualityReport
    by_service: list[ServiceMetrics]
    by_datacenter: list[DatacenterMetrics]
    incident_samples: list[IncidentSample]


class ServiceDiagnosticItem(BaseModel):
    """Structured diagnostic row produced by the SRE Analyzer."""

    service_affected: str
    severity: SeverityLevel
    acid_cap_risk: str
    evidence: str
    recommended_action: str


class DiagnosticReport(BaseModel):
    """Structured executive report contract (Pydantic v2 / Gemini Structured Outputs)."""

    executive_summary: str
    diagnostics: list[ServiceDiagnosticItem]
    top_priorities: list[str]
    data_limitations: list[str]
    generation_mode: Literal["gemini_structured_output", "deterministic_grounded"]
