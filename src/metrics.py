"""Deterministic SRE Observability Metrics Engine (Anti-Hallucination Grounding)."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Sequence

from src.schemas import (
    BankingLogRecord,
    DatacenterMetrics,
    DataQualityReport,
    IncidentSample,
    LatencyStats,
    ServiceMetrics,
    SREMetricsSummary,
)

DEFAULT_METRICS_JSON = Path(__file__).resolve().parent.parent / "data" / "processed" / "sre_metrics_summary.json"


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile over a pre-sorted non-empty list."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(sorted_values[lower], 2)
    weight = rank - lower
    val = sorted_values[lower] * (1.0 - weight) + sorted_values[upper] * weight
    return round(val, 2)


def compute_latency_stats(latencies: Sequence[float]) -> LatencyStats:
    """Compute deterministic mean, p50, p95, p99, and max latency in ms."""
    if not latencies:
        return LatencyStats(mean_ms=0.0, p50_ms=0.0, p95_ms=0.0, p99_ms=0.0, max_ms=0.0)
    ordered = sorted(latencies)
    return LatencyStats(
        mean_ms=round(sum(ordered) / len(ordered), 2),
        p50_ms=_percentile(ordered, 50),
        p95_ms=_percentile(ordered, 95),
        p99_ms=_percentile(ordered, 99),
        max_ms=round(ordered[-1], 2),
    )


def build_sre_metrics_summary(
    records: Sequence[BankingLogRecord],
    data_quality: DataQualityReport,
    samples_per_service: int = 2,
) -> SREMetricsSummary:
    """Aggregate deterministic SRE metrics by service and datacenter + stratified incident samples."""
    total = len(records)
    status_counts = Counter(rec.transaction_status for rec in records)
    non_success_total = total - status_counts.get("SUCCESS", 0)

    by_service_records: dict[str, list[BankingLogRecord]] = defaultdict(list)
    by_dc_records: dict[str, list[BankingLogRecord]] = defaultdict(list)
    for rec in records:
        by_service_records[rec.service_affected].append(rec)
        by_dc_records[rec.datacenter].append(rec)

    service_metrics: list[ServiceMetrics] = []
    incident_samples: list[IncidentSample] = []

    for service_name, svc_recs in sorted(
        by_service_records.items(), key=lambda kv: len(kv[1]), reverse=True
    ):
        svc_status = Counter(r.transaction_status for r in svc_recs)
        svc_total = len(svc_recs)
        svc_non_success = svc_total - svc_status.get("SUCCESS", 0)
        error_counts = Counter(r.error_code for r in svc_recs if r.error_code)

        service_metrics.append(
            ServiceMetrics(
                service_affected=service_name,  # type: ignore[arg-type]
                total_events=svc_total,
                success_count=svc_status.get("SUCCESS", 0),
                failed_count=svc_status.get("FAILED", 0),
                timeout_count=svc_status.get("TIMEOUT", 0),
                pending_count=svc_status.get("PENDING", 0),
                non_success_rate_pct=round((svc_non_success / svc_total) * 100, 2) if svc_total else 0.0,
                latency=compute_latency_stats([r.api_latency_ms for r in svc_recs]),
                top_error_codes=dict(error_counts.most_common(5)),
            )
        )

        # Stratified evidence: highest-latency non-success incidents with non-empty feedback
        non_success_with_feedback = [
            r for r in svc_recs if r.transaction_status != "SUCCESS" and r.customer_feedback
        ]
        non_success_with_feedback.sort(key=lambda r: r.api_latency_ms, reverse=True)
        for sample in non_success_with_feedback[:samples_per_service]:
            incident_samples.append(
                IncidentSample(
                    ticket_id=sample.ticket_id,
                    service_affected=sample.service_affected,
                    transaction_status=sample.transaction_status,
                    error_code=sample.error_code,
                    datacenter=sample.datacenter,
                    api_latency_ms=sample.api_latency_ms,
                    customer_feedback=sample.customer_feedback,
                )
            )

    dc_metrics: list[DatacenterMetrics] = []
    for dc_name, dc_recs in sorted(by_dc_records.items()):
        dc_total = len(dc_recs)
        dc_non_success = sum(1 for r in dc_recs if r.transaction_status != "SUCCESS")
        dc_metrics.append(
            DatacenterMetrics(
                datacenter=dc_name,  # type: ignore[arg-type]
                total_events=dc_total,
                non_success_rate_pct=round((dc_non_success / dc_total) * 100, 2) if dc_total else 0.0,
                latency=compute_latency_stats([r.api_latency_ms for r in dc_recs]),
            )
        )

    return SREMetricsSummary(
        total_events=total,
        overall_non_success_rate_pct=round((non_success_total / total) * 100, 2) if total else 0.0,
        overall_latency=compute_latency_stats([r.api_latency_ms for r in records]),
        status_distribution=dict(status_counts),
        data_quality=data_quality,
        by_service=service_metrics,
        by_datacenter=dc_metrics,
        incident_samples=incident_samples,
    )


def save_metrics_summary(
    summary: SREMetricsSummary,
    output_path: Path | str = DEFAULT_METRICS_JSON,
) -> Path:
    """Persist deterministic SRE metrics summary to JSON."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
    return path
