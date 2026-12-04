"""End-to-end CLI pipeline: Excel ETL -> LGPD Masking -> SRE Metrics -> Grounded Diagnostics."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.analyzer import SRELogAnalyzer, render_executive_markdown
from src.etl import DEFAULT_CLEAN_JSON, DEFAULT_RAW_XLSX, load_and_clean_logs, save_clean_logs
from src.metrics import DEFAULT_METRICS_JSON, build_sre_metrics_summary, save_metrics_summary

DEFAULT_REPORT_MD = Path(__file__).resolve().parent.parent / "docs" / "executive_summary.md"


def run_pipeline(
    raw_xlsx: Path | str = DEFAULT_RAW_XLSX,
    clean_json: Path | str = DEFAULT_CLEAN_JSON,
    metrics_json: Path | str = DEFAULT_METRICS_JSON,
    report_md: Path | str = DEFAULT_REPORT_MD,
    use_llm: bool = False,
) -> Path:
    records, quality_report = load_and_clean_logs(raw_xlsx)
    save_clean_logs(records, clean_json)

    summary = build_sre_metrics_summary(records, quality_report)
    save_metrics_summary(summary, metrics_json)

    analyzer = SRELogAnalyzer(use_llm=use_llm)
    diagnostic = analyzer.analyze(summary)

    markdown = render_executive_markdown(summary, diagnostic)
    out_path = Path(report_md)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Banking App Log Insights SRE pipeline.")
    parser.add_argument("--input", type=Path, default=DEFAULT_RAW_XLSX, help="Path to raw Excel log file.")
    parser.add_argument("--clean-out", type=Path, default=DEFAULT_CLEAN_JSON, help="Path for normalized JSON logs.")
    parser.add_argument("--metrics-out", type=Path, default=DEFAULT_METRICS_JSON, help="Path for SRE metrics JSON.")
    parser.add_argument("--report-out", type=Path, default=DEFAULT_REPORT_MD, help="Path for Markdown executive report.")
    parser.add_argument("--use-llm", action="store_true", help="Use Google Gemini API Structured Outputs (requires GEMINI_API_KEY).")
    args = parser.parse_args()

    out = run_pipeline(
        raw_xlsx=args.input,
        clean_json=args.clean_out,
        metrics_json=args.metrics_out,
        report_md=args.report_out,
        use_llm=args.use_llm,
    )
    print(f"Pipeline completed successfully. Executive report written to: {out}")


if __name__ == "__main__":
    main()
