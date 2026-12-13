# LLMOps runbook assistant

[![eval-gate](https://github.com/AdityaSawant24/llmops-runbook-assistant/actions/workflows/eval.yml/badge.svg)](https://github.com/AdityaSawant24/llmops-runbook-assistant/actions/workflows/eval.yml)

A local RAG assistant that answers on-call questions from ops runbooks, built with the operational pieces an LLM application needs in production: an eval set, a CI gate that blocks regressions, tracing, and latency and token tracking.

Everything runs locally with [Ollama](https://ollama.com). No API keys, no cloud costs. All runbooks are made up for this project.

## Architecture

```mermaid
flowchart TD
    Q[Question] --> S[search.py<br/>embed question]
    R[(runbooks/*.md)] --> C[Split into sections<br/>and embed once]
    C --> I[(index/<br/>cached vectors)]
    I --> S
    S -->|top 3 chunks| A[answer.py<br/>grounded prompt]
    A --> L[llama3.2:3b<br/>via Ollama]
    L --> O[Answer + sources]
    A --> J[(logs/requests.jsonl<br/>latency, tokens, cost)]
    A -.->|OpenTelemetry spans| P[Phoenix<br/>trace viewer]
    E[evals/run_evals.py<br/>30 questions] --> A
    E --> G{Pass rate<br/>≥ 80%?}
    G -->|no| F[Exit 1:<br/>CI check fails]
```

| Part | What it does |
|---|---|
| `search.py` | Splits each runbook into one chunk per section, embeds them with `nomic-embed-text`, and finds the closest chunks to a question by cosine similarity. Vectors are cached and rebuilt only when a runbook changes. |
| `answer.py` | Sends the question and the top 3 chunks to `llama3.2:3b` with a grounding prompt: answer only from the excerpts, keep exact numbers, otherwise say "I don't know". Logs latency, tokens and an example cost per request. |
| `evals/` | 30 questions with the facts each answer must contain and the runbook it should come from, including 4 questions the runbooks cannot answer. |
| `.github/workflows/eval.yml` | Runs the evals on every push and pull request, and fails the check if the pass rate drops below 80%. |

## Results

Same 30 questions, same model (`llama3.2:3b`), on a laptop GPU and on a free GitHub Actions runner (CPU only):

| Metric | Laptop (RTX 4050, 6 GB) | GitHub Actions (CPU) |
|---|---|---|
| Answer pass rate | 100% (30 of 30) | 100% (30 of 30) |
| Retrieval hit rate | 100% | 100% |
| Latency, average | 575 ms | 7.4 s |
| Latency, p95 | 1.1 s | 11.5 s |
| Tokens for the full run | 8,962 in, 719 out | 8,962 in, 720 out |

Answer quality is the same on CPU and GPU. Only latency changes, about 13 times slower on CPU, which is fine for a correctness check but not for serving users. On the laptop, the first request after the models unload takes 8.9 s (cold start), against 1.4 s warm.

**Checking the gate works:** a 100% score could mean the test is too easy, so I removed two runbooks on purpose. The pass rate dropped to 67%, and the gate failed with exit code 1. With the runbooks restored, it went back to 100%.

## Tracing

Each question produces one OpenTelemetry trace with three spans (`answer` → `search` → `llm`), using OpenInference attribute names so [Arize Phoenix](https://github.com/Arize-ai/phoenix) can show the retrieved chunks, the full prompt, the answer and the token counts.

![A traced question in Phoenix](docs/trace.png)

*A traced out-of-scope question: search returned unrelated runbooks, and the grounding prompt made the model refuse instead of hallucinating.*

Tracing is off by default, so the app and CI run without a collector. The spans use the standard OpenTelemetry API, so they could go to any OTLP backend.

## Run it

Requirements: Python 3.12, [Ollama](https://ollama.com), and about 3 GB of disk for the models.

```bash
ollama pull llama3.2:3b
ollama pull nomic-embed-text

python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell
# source .venv/bin/activate         # Linux or macOS
pip install -r requirements.txt

python search.py "What do I do when the disk is full?"
python answer.py "What do I do when the disk is full?"
python evals/run_evals.py
```

To see traces, install the Phoenix server (`pip install arize-phoenix`), run `phoenix serve` in a second terminal, set `PHOENIX_TRACING=1`, and open http://localhost:6006.

## Design choices

- **Plain Python, no framework.** Every step of retrieval and generation is visible and easy to explain.
- **Temperature 0.** The same question gives the same answer, so eval scores are repeatable.
- **Fact checks, not an LLM judge.** Each answer must contain specific facts, like `8 replicas` or `/var/log/app`. This is fast, free and deterministic. The trade-off is that a correct answer worded differently can fail.
- **Retrieval scored separately from answers**, so a failure can be traced to search or to the model.
- **Same model in CI as locally.** GitHub's free runners have no GPU, so CI runs on CPU. It is slower, but tests what ships. Scores can differ slightly from GPU, so the threshold leaves room.
- **CI skips documentation-only changes.** Edits to Markdown files or `docs/` do not start a 6-minute eval run.
- **Example cost.** The local model costs nothing per request, so tokens are priced at example rates to show how spend would be tracked for a hosted model. The rates are illustrative, not a provider's price list.

## Next steps

- Drop retrieved chunks below a minimum similarity score
- Add an LLM-as-judge score alongside the fact checks
- Serve the model with vLLM on Kubernetes, with Prometheus and Grafana dashboards