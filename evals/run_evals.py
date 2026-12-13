#!/usr/bin/env python3
"""
Run the eval set and score the assistant.

For each question in questions.json it checks two things:
  - retrieval: did search return a chunk from the expected runbook?
  - answer:    does the answer contain every required fact?
               A fact written as "a|b" passes if either a or b appears.

Questions with "expected_source": null are outside the runbooks, and the
assistant must say "I don't know".

Exits with code 1 if the answer pass rate is below --min-pass-rate, so a
pipeline can block a change that makes the assistant worse.

Usage:
    python evals/run_evals.py
    python evals/run_evals.py --min-pass-rate 0.9
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

# answer.py is in the folder above this one, so tell Python to look there too.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from answer import answer  # noqa: E402

EVAL_DIR = Path(__file__).parent


def contains_fact(text, fact):
    """True if any of the '|'-separated alternatives appears in the text (case-insensitive)."""
    text = text.lower().replace("\u2019", "'")   # treat a curly apostrophe like a straight one
    return any(alt.lower() in text for alt in fact.split("|"))


def score(case, record):
    """Return (retrieval_ok, answer_ok, missing_facts) for one question."""
    expected = case["expected_source"]
    retrieval_ok = None if expected is None else any(s.startswith(expected) for s in record["sources"])
    missing = [f for f in case["must_contain"] if not contains_fact(record["answer"], f)]
    return retrieval_ok, not missing, missing


def main():
    parser = argparse.ArgumentParser(description="Score the runbook assistant against the eval set.")
    parser.add_argument("--questions", default=str(EVAL_DIR / "questions.json"))
    parser.add_argument("--min-pass-rate", type=float, default=0.8,
                        help="fail (exit 1) if fewer than this share of answers pass")
    parser.add_argument("--out", default=str(EVAL_DIR / "results.json"), help="where to save detailed results")
    args = parser.parse_args()

    cases = json.loads(Path(args.questions).read_text(encoding="utf-8"))

    try:
        answer("warm-up")   # load both models first, so cold start does not skew the latency numbers
        results = []
        for case in cases:
            record = answer(case["question"])
            retrieval_ok, answer_ok, missing = score(case, record)
            results.append({**case, **record, "retrieval_ok": retrieval_ok,
                            "answer_ok": answer_ok, "missing": missing})
            verdict = "PASS" if answer_ok else "FAIL"
            note = "" if answer_ok else f"  missing: {', '.join(missing)}"
            if retrieval_ok is False:
                note += "  (wrong runbook retrieved)"
            print(f"[{verdict}] {case['id']:<8} {record['total_ms']:>6} ms{note}")
    except ConnectionError:
        print("Cannot reach Ollama. Is it running?", file=sys.stderr)
        return 2

    answered = [r for r in results if r["answer_ok"]]
    in_scope = [r for r in results if r["retrieval_ok"] is not None]
    latencies = [r["total_ms"] for r in results]
    pass_rate = len(answered) / len(results)

    summary = {
        "questions": len(results),
        "answer_pass_rate": round(pass_rate, 3),
        "retrieval_hit_rate": round(sum(r["retrieval_ok"] for r in in_scope) / len(in_scope), 3),
        "latency_ms_avg": round(float(np.mean(latencies))),
        "latency_ms_p95": round(float(np.percentile(latencies, 95))),
        "tokens_in": sum(r["input_tokens"] for r in results),
        "tokens_out": sum(r["output_tokens"] for r in results),
        "example_cost_usd": round(sum(r["example_cost_usd"] for r in results), 6),
        "model": results[0]["model"],
    }
    Path(args.out).write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")

    print("\n== Summary ==")
    for key, value in summary.items():
        print(f"  {key:<20} {value}")

    if pass_rate < args.min_pass_rate:
        print(f"\nFAILED: answer pass rate {pass_rate:.0%} is below the minimum {args.min_pass_rate:.0%}")
        return 1
    print(f"\nPASSED: answer pass rate {pass_rate:.0%} meets the minimum {args.min_pass_rate:.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())