"""Unit tests for deterministic SRE metrics calculation and end-to-end grounded pipeline."""

from __future__ import annotations

from pathlib import Path

from src.analyzer import SRELogAnalyzer, render_executive_markdown
from src.etl import load_and_clean_logs
from src.metrics import build_sre_metrics_summary, compute_latency_stats
from src.pipeline import run_pipeline


def test_compute_latency_stats_percentiles() -> None:
    stats = compute_latency_stats([100.0, 200.0, 300.0, 400.0, 500.0])
    assert stats.mean_ms == 300.0
    assert stats.p50_ms == 300.0
    assert stats.max_ms == 500.0
    assert stats.p95_ms >= stats.p50_ms
    assert stats.p99_ms >= stats.p95_ms


def test_sre_metrics_summary_matches_dataset_totals() -> None:
    records, quality = load_and_clean_logs()
    summary = build_sre_metrics_summary(records, quality)

    assert summary.total_events == 1200
    assert sum(svc.total_events for svc in summary.by_service) == 1200
    assert sum(dc.total_events for dc in summary.by_datacenter) == 1200
    assert len(summary.by_service) == 5
    assert len(summary.by_datacenter) == 3

    pix = next(svc for svc in summary.by_service if svc.service_affected == "Pix")
    assert pix.total_events == 414
    assert pix.non_success_rate_pct > 0.0
    assert summary.overall_latency.p95_ms > summary.overall_latency.p50_ms


def test_deterministic_analyzer_and_pipeline_end_to_end(tmp_path: Path) -> None:
    clean_out = tmp_path / "clean.json"
    metrics_out = tmp_path / "metrics.json"
    report_out = tmp_path / "report.md"

    generated = run_pipeline(
        clean_json=clean_out,
        metrics_json=metrics_out,
        report_md=report_out,
        use_llm=False,
    )
    assert generated.exists()
    assert clean_out.exists()
    assert metrics_out.exists()

    content = report_out.read_text(encoding="utf-8")
    assert "Pix" in content
    assert "DC_SP" in content
    assert "DC_RJ" in content
    assert "DC_MG" in content
    assert "ACID" in content
    assert "1014" in content

    records, quality = load_and_clean_logs()
    summary = build_sre_metrics_summary(records, quality)
    diagnostic = SRELogAnalyzer(use_llm=False).analyze(summary)
    assert diagnostic.generation_mode == "deterministic_grounded"
    assert len(diagnostic.diagnostics) == 5
    md = render_executive_markdown(summary, diagnostic)
    assert "Resumo Executivo Técnico" in md
