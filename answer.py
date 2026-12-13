#!/usr/bin/env python3
"""
Answer a question from the runbooks (retrieval-augmented generation).

  1. Find the most relevant runbook chunks with search.py.
  2. Send the question and those chunks to a local LLM through Ollama.
  3. Print the answer with its sources, and record latency, tokens and an
     example cost in logs/requests.jsonl, one JSON line per question.

Usage:
    python answer.py "What do I do when the disk is full?"
    python answer.py "How do I roll back?" --top 5
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import ollama
from opentelemetry import trace

from search import search

CHAT_MODEL = "llama3.2:3b"
LOG_FILE = Path(__file__).parent / "logs" / "requests.jsonl"

# Example prices per million tokens, to show how cost would be tracked for a
# hosted model. The local model itself costs nothing per request.
EXAMPLE_PRICE_PER_M_INPUT = 0.15
EXAMPLE_PRICE_PER_M_OUTPUT = 0.60

# Tracing is off unless PHOENIX_TRACING=1, so the app and the CI eval gate run without a Phoenix server.
# When on, spans go to Phoenix at http://localhost:6006 and use OpenInference attribute names,
# which Phoenix shows as a retriever step and an LLM step.
if os.environ.get("PHOENIX_TRACING") == "1":
    from phoenix.otel import register
    register(project_name="runbook-assistant", batch=True)
tracer = trace.get_tracer("runbook-assistant")

SYSTEM_PROMPT = (
    "You are an on-call assistant. Answer the question using only the runbook "
    "excerpts provided. Keep exact numbers, thresholds and commands as written. "
    "If the excerpts do not contain the answer, reply exactly: "
    "I don't know based on the runbooks."
)


def build_prompt(question, chunks):
    """Put the retrieved chunks and the question into one user message."""
    context = "\n\n".join(f"[{c['source']} > {c['section']}]\n{c['text']}" for c in chunks)
    return f"Runbook excerpts:\n\n{context}\n\nQuestion: {question}"


def answer(question, top=3):
    """Return the answer plus everything needed to log and evaluate it.
    Creates one trace: a parent 'answer' span with a 'search' span and an 'llm' span inside it."""
    with tracer.start_as_current_span("answer") as root:
        root.set_attribute("openinference.span.kind", "CHAIN")
        root.set_attribute("input.value", question)
        start = time.perf_counter()

        with tracer.start_as_current_span("search") as span:
            span.set_attribute("openinference.span.kind", "RETRIEVER")
            span.set_attribute("input.value", question)
            chunks = search(question, top)
            for i, c in enumerate(chunks):
                span.set_attribute(f"retrieval.documents.{i}.document.id", f"{c['source']} > {c['section']}")
                span.set_attribute(f"retrieval.documents.{i}.document.score", c["score"])
                span.set_attribute(f"retrieval.documents.{i}.document.content", c["text"])
        search_ms = (time.perf_counter() - start) * 1000

        prompt = build_prompt(question, chunks)
        with tracer.start_as_current_span("llm") as span:
            span.set_attribute("openinference.span.kind", "LLM")
            span.set_attribute("llm.model_name", CHAT_MODEL)
            span.set_attribute("input.value", prompt)
            response = ollama.chat(
                model=CHAT_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                options={"temperature": 0},   # same question, same answer: needed for repeatable evals
            )
            input_tokens = response.prompt_eval_count or 0
            output_tokens = response.eval_count or 0
            text = response.message.content.strip()
            span.set_attribute("output.value", text)
            span.set_attribute("llm.token_count.prompt", input_tokens)
            span.set_attribute("llm.token_count.completion", output_tokens)
            span.set_attribute("llm.token_count.total", input_tokens + output_tokens)
        total_ms = (time.perf_counter() - start) * 1000

        cost = (input_tokens * EXAMPLE_PRICE_PER_M_INPUT + output_tokens * EXAMPLE_PRICE_PER_M_OUTPUT) / 1_000_000
        root.set_attribute("output.value", text)

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "question": question,
        "answer": text,
        "sources": [f"{c['source']} > {c['section']}" for c in chunks],
        "model": CHAT_MODEL,
        "search_ms": round(search_ms),
        "llm_ms": round(total_ms - search_ms),
        "total_ms": round(total_ms),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "example_cost_usd": round(cost, 6),
    }


def log_request(record):
    """Append one JSON line per question, so latency and cost can be reported later."""
    LOG_FILE.parent.mkdir(exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Answer a question from the runbooks.")
    parser.add_argument("question", help="the question to answer")
    parser.add_argument("--top", type=int, default=3, help="how many runbook chunks to use")
    args = parser.parse_args()

    try:
        record = answer(args.question, args.top)
    except ollama.ResponseError as err:
        print(f"Ollama error: {err}. Are both models pulled?", file=sys.stderr)
        return 2
    except ConnectionError:
        print("Cannot reach Ollama. Is it running?", file=sys.stderr)
        return 2

    log_request(record)
    print(record["answer"])
    print("\nSources:")
    for s in record["sources"]:
        print(f"  - {s}")
    print(f"\n{record['total_ms']} ms (search {record['search_ms']} ms, LLM {record['llm_ms']} ms) | "
          f"{record['input_tokens']} in / {record['output_tokens']} out tokens | "
          f"example cost ${record['example_cost_usd']:.6f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())