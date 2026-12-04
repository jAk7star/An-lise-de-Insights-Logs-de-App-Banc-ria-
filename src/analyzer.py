"""SRE Root-Cause Analyzer backed by Google Gemini Structured Outputs + Deterministic Fallback."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from src.schemas import (
    DiagnosticReport,
    ServiceDiagnosticItem,
    ServiceMetrics,
    SeverityLevel,
    SREMetricsSummary,
)

load_dotenv()

DEFAULT_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "sre_root_cause_v1.md"


def _classify_severity(svc: ServiceMetrics) -> SeverityLevel:
    if svc.service_affected == "Pix" or svc.non_success_rate_pct >= 55.0 or svc.latency.p95_ms >= 6500:
        return "CRITICAL"
    if svc.service_affected == "Chatbot":
        return "UNSATISFACTORY"
    if svc.service_affected == "API_Auth":
        return "UNSTABLE"
    if svc.non_success_rate_pct >= 30.0 or svc.latency.p95_ms >= 4000:
        return "DEGRADED"
    return "HEALTHY"


def _recommended_action(service_name: str) -> str:
    actions = {
        "Pix": "Revisar políticas de retry com backoff exponencial, idempotência (idempotency keys) e timeouts de banco/gateway.",
        "API_Auth": "Implantar circuit breaker, cache distribuído de sessões/tokens e monitoramento sintético de login.",
        "Chatbot": "Evoluir o pipeline do assistente com busca semântica híbrida (RAG + filtros de domínio) e avaliação de contexto.",
        "API_Core": "Instrumentar tracing distribuído (OpenTelemetry) para isolar gargalos de latência p95/p99 por datacenter.",
        "ConsultaSaldo": "Avaliar réplicas de leitura (read replicas) e cache de curta duração com invalidação segura.",
    }
    return actions.get(service_name, "Reforçar observabilidade (logs estruturados, métricas p95/p99 e alertas de SLO).")


def _build_deterministic_report(summary: SREMetricsSummary) -> DiagnosticReport:
    """Generate a 100% grounded diagnostic report directly from deterministic SRE metrics."""
    samples_by_service: dict[str, list[str]] = {}
    for sample in summary.incident_samples:
        samples_by_service.setdefault(sample.service_affected, []).append(sample.ticket_id)

    diagnostics: list[ServiceDiagnosticItem] = []
    for svc in summary.by_service:
        top_errors = ", ".join(f"{k} ({v})" for k, v in list(svc.top_error_codes.items())[:3]) or "Sem códigos de erro"
        sample_refs = ", ".join(samples_by_service.get(svc.service_affected, [])[:2])
        evidence = (
            f"{svc.total_events} eventos; taxa não-sucesso {svc.non_success_rate_pct:.1f}% "
            f"(FAILED={svc.failed_count}, TIMEOUT={svc.timeout_count}, PENDING={svc.pending_count}); "
            f"p95={svc.latency.p95_ms:.0f} ms, max={svc.latency.max_ms:.0f} ms; "
            f"erros: {top_errors}"
            + (f"; amostras: {sample_refs}" if sample_refs else "")
        )
        diagnostics.append(
            ServiceDiagnosticItem(
                service_affected=svc.service_affected,
                severity=_classify_severity(svc),
                acid_cap_risk=(
                    "Indeterminado com os logs atuais — requer telemetria de banco de dados, locks e replicação "
                    "para comprovar violação ACID ou trade-off CAP."
                ),
                evidence=evidence,
                recommended_action=_recommended_action(svc.service_affected),
            )
        )

    pix_svc = next((s for s in summary.by_service if s.service_affected == "Pix"), summary.by_service[0])
    exec_summary = (
        f"A análise determinística de {summary.total_events:,} eventos válidos revelou taxa global de não-sucesso "
        f"de {summary.overall_non_success_rate_pct:.1f}%, latência média de {summary.overall_latency.mean_ms:.0f} ms, "
        f"p95 de {summary.overall_latency.p95_ms:.0f} ms e pico máximo de {summary.overall_latency.max_ms:.0f} ms. "
        f"O serviço {pix_svc.service_affected} concentra o maior volume ({pix_svc.total_events} registros) e "
        f"taxa de não-sucesso de {pix_svc.non_success_rate_pct:.1f}%, demandando ação imediata de SRE. "
        f"Na etapa de Data Quality, foram descartadas {summary.data_quality.empty_rows_dropped} linhas vazias, "
        f"corrigidos {summary.data_quality.mojibake_repaired_count} textos com mojibake UTF-8/Latin-1 e "
        f"identificados {summary.data_quality.missing_feedback_count} registros ({summary.data_quality.missing_feedback_pct:.1f}%) "
        f"sem texto de feedback."
    )

    return DiagnosticReport(
        executive_summary=exec_summary,
        diagnostics=diagnostics,
        top_priorities=[
            "Estabilização do Pix: auditar timeouts de gateway/DB e aplicar idempotência + retry com backoff.",
            "Observabilidade SRE: dashboards de SLO com latência p50/p95/p99 e taxa de erro por serviço e datacenter (DC_SP, DC_RJ, DC_MG).",
            "Qualidade de Dados na Ingestão: corrigir encoding UTF-8 na origem e eliminar eventos gravados sem feedback estruturado.",
        ],
        data_limitations=[
            "Ausência de métricas de infraestrutura de banco de dados (CPU, memória, deadlocks, lag de replicação) impede confirmar violações ACID ou trade-offs do Teorema CAP.",
            f"{summary.data_quality.missing_feedback_count} registros ({summary.data_quality.missing_feedback_pct:.1f}%) chegaram com `customer_feedback` vazio.",
        ],
        generation_mode="deterministic_grounded",
    )


class SRELogAnalyzer:
    """Produces structured executive diagnostics via Google Gemini API or deterministic grounding."""

    def __init__(self, use_llm: bool = False, prompt_path: Path | str = DEFAULT_PROMPT_PATH) -> None:
        self.use_llm = use_llm
        self.prompt_path = Path(prompt_path)
        self._api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self._model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    def analyze(self, summary: SREMetricsSummary) -> DiagnosticReport:
        """Analyze deterministic SRE metrics using Gemini Structured Outputs or offline fallback."""
        if self.use_llm and self._api_key:
            return self._analyze_with_gemini(summary)
        return _build_deterministic_report(summary)

    def _analyze_with_gemini(self, summary: SREMetricsSummary) -> DiagnosticReport:
        from google import genai
        from google.genai import types

        system_prompt = self.prompt_path.read_text(encoding="utf-8")
        client = genai.Client(api_key=self._api_key)
        contents = (
            f"{system_prompt}\n\n"
            "## Payload Determinístico de Métricas SRE (Fonte Única de Verdade)\n"
            f"```json\n{summary.model_dump_json(indent=2)}\n```\n"
        )
        response = client.models.generate_content(
            model=self._model_name,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=DiagnosticReport,
                temperature=0.0,
            ),
        )
        report = DiagnosticReport.model_validate_json(response.text)
        report.generation_mode = "gemini_structured_output"
        return report


def render_executive_markdown(summary: SREMetricsSummary, report: DiagnosticReport) -> str:
    """Render an auditable, GitHub-ready Markdown executive summary."""
    lines = [
        "# 📊 Resumo Executivo Técnico — Diagnóstico SRE de Logs Bancários",
        "",
        f"> **Modo de Geração:** `{report.generation_mode}` | **Eventos Auditados:** `{summary.total_events}` | **Conformidade LGPD:** Redação PII ativa (`{summary.data_quality.pii_redactions_applied}` ocorrências mascaradas)",
        "",
        "## 1. Sumário Executivo",
        "",
        report.executive_summary,
        "",
        "## 2. Auditoria de Qualidade de Dados (ETL & Normalização)",
        "",
        "| Métrica de Qualidade | Valor |",
        "| :--- | :---: |",
        f"| Linhas brutas lidas do `.xlsx` | {summary.data_quality.raw_rows_read} |",
        f"| Linhas totalmente vazias descartadas | {summary.data_quality.empty_rows_dropped} |",
        f"| Registros válidos validados (Pydantic v2) | {summary.data_quality.valid_records} |",
        f"| `ticket_id` duplicados | {summary.data_quality.duplicate_ticket_ids} |",
        f"| Textos com *mojibake* UTF-8/Latin-1 corrigidos | {summary.data_quality.mojibake_repaired_count} |",
        f"| Registros sem `customer_feedback` | {summary.data_quality.missing_feedback_count} ({summary.data_quality.missing_feedback_pct:.2f}%) |",
        f"| Redações de PII (LGPD / Zero-Exposure) | {summary.data_quality.pii_redactions_applied} |",
        "",
        "## 3. Métricas Determinísticas de Latência & Confiabilidade por Serviço",
        "",
        "| Serviço | Eventos | Não-Sucesso (%) | Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Máx (ms) | Principais Códigos de Erro |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]

    for svc in summary.by_service:
        top_err = ", ".join(f"`{k}` ({v})" for k, v in list(svc.top_error_codes.items())[:3]) or "—"
        lines.append(
            f"| **{svc.service_affected}** | {svc.total_events} | {svc.non_success_rate_pct:.1f}% "
            f"| {svc.latency.mean_ms:.0f} | {svc.latency.p50_ms:.0f} | {svc.latency.p95_ms:.0f} "
            f"| {svc.latency.p99_ms:.0f} | {svc.latency.max_ms:.0f} | {top_err} |"
        )

    lines.extend(
        [
            "",
            "## 4. Distribuição por Datacenter",
            "",
            "| Datacenter | Eventos | Não-Sucesso (%) | Média (ms) | p95 (ms) | p99 (ms) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for dc in summary.by_datacenter:
        lines.append(
            f"| **{dc.datacenter}** | {dc.total_events} | {dc.non_success_rate_pct:.1f}% "
            f"| {dc.latency.mean_ms:.0f} | {dc.latency.p95_ms:.0f} | {dc.latency.p99_ms:.0f} |"
        )

    lines.extend(
        [
            "",
            "## 5. Tabela de Diagnóstico Arquitetural e Ações",
            "",
            "| Serviço | Severidade | Risco ACID/CAP | Evidência Auditável | Ação Recomendada |",
            "| :--- | :---: | :--- | :--- | :--- |",
        ]
    )
    for item in report.diagnostics:
        lines.append(
            f"| **{item.service_affected}** | `{item.severity}` | {item.acid_cap_risk} "
            f"| {item.evidence} | {item.recommended_action} |"
        )

    lines.extend(["", "## 6. Prioridades de Engenharia", ""])
    for idx, prio in enumerate(report.top_priorities, start=1):
        lines.append(f"{idx}. {prio}")

    lines.extend(["", "## 7. Limitações Explícitas dos Dados", ""])
    for lim in report.data_limitations:
        lines.append(f"- {lim}")

    return "\n".join(lines) + "\n"
