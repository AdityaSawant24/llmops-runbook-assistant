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
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import ollama

from search import search

CHAT_MODEL = "llama3.2:3b"
LOG_FILE = Path(__file__).parent / "logs" / "requests.jsonl"

# Example prices per million tokens, to show how cost would be tracked for a
# hosted model. The local model itself costs nothing per request.
EXAMPLE_PRICE_PER_M_INPUT = 0.15
EXAMPLE_PRICE_PER_M_OUTPUT = 0.60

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
    """Return the answer plus everything needed to log and evaluate it."""
    start = time.perf_counter()
    chunks = search(question, top)
    search_ms = (time.perf_counter() - start) * 1000

    response = ollama.chat(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(question, chunks)},
        ],
        options={"temperature": 0},   # same question, same answer: needed for repeatable evals
    )
    total_ms = (time.perf_counter() - start) * 1000

    input_tokens = response.prompt_eval_count or 0
    output_tokens = response.eval_count or 0
    cost = (input_tokens * EXAMPLE_PRICE_PER_M_INPUT + output_tokens * EXAMPLE_PRICE_PER_M_OUTPUT) / 1_000_000

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "question": question,
        "answer": response.message.content.strip(),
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