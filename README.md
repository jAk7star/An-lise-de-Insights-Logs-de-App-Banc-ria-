# 🏦 Banking App Log Insights & SRE Observability Pipeline

![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)
![Pydantic](https://img.shields.io/badge/Validation-Pydantic%20v2-green.svg)
![Gemini API](https://img.shields.io/badge/AI-Google%20GenAI%20Structured%20Outputs-orange.svg)
![LGPD](https://img.shields.io/badge/Privacy-Zero--Exposure%20PII%20Redaction-purple.svg)
![CI](https://github.com/jAk7star/An-lise-de-Insights-Logs-de-App-Banc-ria-/actions/workflows/ci.yml/badge.svg)

Pipeline reproduzível de **Engenharia de Dados, Qualidade de Dados (LGPD/Zero-Exposure), Observabilidade SRE e Diagnóstico Assistido por IA (Google Gemini API)** aplicado a **1.200 eventos simulados** de um aplicativo bancário (`Pix`, `API_Auth`, `API_Core`, `ConsultaSaldo` e `Chatbot`).

---

## 🏗️ Arquitetura do Pipeline (Anti-Alucinação & Zero-Exposure)

Em vez de enviar uma planilha bruta para um LLM (o que causa alucinações numéricas e exposição de dados pessoais), o pipeline separa **cálculo determinístico** de **raciocínio diagnóstico**:

```text
[data/raw/banco_logs_simulados_1200.xlsx]
                    │
                    ▼
   1. ETL & Data Quality (src/etl.py)
      • Descarta linhas vazias e audita duplicatas
      • Corrige mojibake UTF-8/Latin-1 (1.014 registros)
      • Converte datas seriais do Excel -> ISO-8601 UTC
      • Redação PII determinística via Regex (LGPD)
      • Validação estrita de schema (Pydantic v2)
                    │
                    ▼
   2. Motor SRE Determinístico (src/metrics.py)
      • Latência média, p50, p95, p99 e máx por serviço/DC
      • Taxa de não-sucesso (FAILED / TIMEOUT / PENDING)
      • Matriz service_affected × error_code
      • Amostras estratificadas rastreáveis por ticket_id
                    │
                    ▼
   3. SRE Analyzer (src/analyzer.py)
      • Google Gemini API (Structured Outputs -> DiagnosticReport)
      • Fallback 100% determinístico offline (CI / zero-cost)
                    │
                    ▼
   [docs/executive_summary.md + data/processed/*.json]
```

---

## 📈 Principais Achados Auditáveis (1.200 Eventos Válidos)

### Auditoria de Qualidade de Dados (ETL)
- **1.202 linhas brutas lidas** → **2 linhas totalmente vazias descartadas** → **1.200 eventos válidos** (`0` duplicatas de `ticket_id`).
- **1.014 feedbacks com corrupção de encoding (*mojibake* UTF-8/Latin-1)** detectados e reparados automaticamente (ex.: `nÃ£o confirmou` → `não confirmou`).
- **36 registros (3,0%)** com `customer_feedback` vazio sinalizados explicitamente como limitação de qualidade de dados.

### Confiabilidade & Latência por Serviço (Métricas Determinísticas)

| Serviço | Eventos | Não-Sucesso (%) | Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Máx (ms) | Principais Códigos de Erro |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Pix** | 414 | 48.5% | 2402 | 878 | 7002 | 7547 | 7835 | `ERR_GATEWAY_TIMEOUT` (31), `ERR_TIMEOUT` (30), `WARN_PENDING_COMMIT` (25) |
| **ConsultaSaldo** | 225 | 42.2% | 2099 | 797 | 6698 | 7428 | 7734 | `ERR_VALIDATION` (15), `ERR_GATEWAY_TIMEOUT` (14), `ERR_AUTH` (13) |
| **API_Core** | 203 | 45.3% | 2121 | 837 | 6492 | 7362 | 7697 | `ERR_NETWORK` (15), `ERR_VALIDATION` (13), `ERR_GATEWAY_TIMEOUT` (12) |
| **Chatbot** | 198 | 46.0% | 2359 | 804 | 7142 | 7548 | 7688 | `ERR_NETWORK` (19), `WARN_RETRY` (15), `WARN_PENDING_COMMIT` (13) |
| **API_Auth** | 160 | 50.0% | 2544 | 1042 | 7140 | 7422 | 7532 | `ERR_GATEWAY_TIMEOUT` (12), `ERR_AUTH` (12), `ERR_DB_TIMEOUT` (12) |

> **Honestidade Epistêmica (ACID / Teorema CAP & FinOps):** Como os logs de aplicação não contêm telemetria de engine de banco de dados (locks, CPU, memória, lag de replicação), o relatório explicita essa limitação em vez de inferir violações ACID/CAP sem evidência. Em FinOps de contexto (`python -m src.token_report`), o resumo enviado ao LLM (`sre_metrics_summary.json`: `7.075 bytes` / `~1.766 tokens` estimados via `ceil(chars/4)`) é **98,02% menor em bytes** (`~98,01%` em tokens estimados) do que o arquivo limpo completo (`banking_logs_clean.json`: `358.161 bytes` / `~88.938 tokens`). A contagem em tokens é heurística, não faturada pelo tokenizer do Gemini.

Veja o relatório completo gerado pelo pipeline em [`docs/executive_summary.md`](docs/executive_summary.md).

---

## 📂 Estrutura do Repositório

```text
.
├── .github/workflows/ci.yml           # CI no GitHub Actions (Python 3.11 & 3.13: pytest + smoke-test)
├── data/
│   ├── raw/
│   │   └── banco_logs_simulados_1200.xlsx
│   └── processed/
│       ├── banking_logs_clean.json    # Logs normalizados (UTF-8, ISO-8601, LGPD-safe)
│       └── sre_metrics_summary.json   # Payload determinístico de grounding SRE
├── docs/
│   ├── executive_summary.md           # Relatório executivo técnico gerado automaticamente
│   └── legacy/                        # Artefatos originais (.docx) preservados como histórico
├── prompts/
│   └── sre_root_cause_v1.md           # Prompt versionado com regras anti-alucinação e LGPD
├── src/
│   ├── __init__.py
│   ├── schemas.py                     # Contratos Pydantic v2 (Logs, Data Quality, SRE & LLM Output)
│   ├── etl.py                         # Ingestão Excel, reparo de mojibake, datas e redação PII (Regex)
│   ├── metrics.py                     # Cálculo determinístico de p50/p95/p99 e matrizes de erro
│   ├── analyzer.py                    # Google Gemini Structured Outputs + fallback determinístico
│   └── pipeline.py                    # Orquestrador CLI ponta a ponta
├── tests/
│   ├── test_etl_and_lgpd.py           # Testes de mojibake, datas, PII/LGPD e validação Pydantic
│   └── test_metrics_and_pipeline.py   # Testes de percentis SRE e execução ponta a ponta
├── .env.example
├── requirements.txt
└── README.md
```

---

## ⚙️ Como Executar Localmente

```bash
git clone https://github.com/jAk7star/An-lise-de-Insights-Logs-de-App-Banc-ria-.git
cd An-lise-de-Insights-Logs-de-App-Banc-ria-

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt

# 1. Executar a suíte de testes unitários (ETL, LGPD, SRE Metrics)
pytest -v

# 2. Rodar o pipeline completo em modo determinístico (offline, sem chave de API)
python -m src.pipeline
```

### Modo Opcional com Google Gemini API (`Structured Outputs`)

```bash
cp .env.example .env
# Preencha GEMINI_API_KEY no arquivo .env
python -m src.pipeline --use-llm
```
