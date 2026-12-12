#!/usr/bin/env python3
"""
Search the runbooks by meaning.

Steps:
  1. Split each runbook into chunks, one per "## " section.
  2. Turn each chunk into a vector (a list of numbers) with an embedding model.
  3. For a question, embed it the same way and return the chunks whose
     vectors point in the most similar direction (cosine similarity).

The vectors are saved in index/ so they are only rebuilt when a runbook changes.

Usage:
    python search.py "What do I do when the disk is full?"
    python search.py "payment timeouts" --top 5
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import ollama

EMBED_MODEL = "nomic-embed-text"
RUNBOOK_DIR = Path(__file__).parent / "runbooks"
INDEX_DIR = Path(__file__).parent / "index"


def load_chunks(folder=RUNBOOK_DIR):
    """Split every runbook into one chunk per '## ' section.
    Each chunk starts with the runbook title, so it makes sense on its own."""
    chunks = []
    for path in sorted(folder.glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        title = lines[0].lstrip("# ").strip()
        section, body = "Overview", []
        for line in lines[1:] + ["## END"]:
            if line.startswith("## "):
                text = "\n".join(body).strip()
                if text:
                    chunks.append({
                        "source": path.name,
                        "section": section,
                        "text": f"{title}\n{section}\n{text}",
                    })
                section, body = line[3:].strip(), []
            else:
                body.append(line)
    return chunks


def embed(texts, kind):
    """Return one unit-length vector per text.
    nomic-embed-text expects a prefix saying whether the text is a document or a query."""
    prefix = "search_document: " if kind == "document" else "search_query: "
    response = ollama.embed(model=EMBED_MODEL, input=[prefix + t for t in texts])
    vectors = np.array(response.embeddings, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def fingerprint(chunks):
    """A hash of all chunk text. If any runbook changes, the hash changes."""
    return hashlib.sha256(json.dumps(chunks, sort_keys=True).encode()).hexdigest()


def load_index():
    """Load the saved index, or rebuild it if it is missing or out of date."""
    chunks = load_chunks()
    meta_path, vec_path = INDEX_DIR / "chunks.json", INDEX_DIR / "vectors.npy"
    if meta_path.exists() and vec_path.exists():
        saved = json.loads(meta_path.read_text(encoding="utf-8"))
        if saved["fingerprint"] == fingerprint(chunks):
            return saved["chunks"], np.load(vec_path)

    print(f"Building index: {len(chunks)} chunks...", file=sys.stderr)
    vectors = embed([c["text"] for c in chunks], kind="document")
    INDEX_DIR.mkdir(exist_ok=True)
    np.save(vec_path, vectors)
    meta_path.write_text(json.dumps({"fingerprint": fingerprint(chunks), "chunks": chunks}, indent=2),
                         encoding="utf-8")
    return chunks, vectors


def search(question, top=3):
    """Return the top chunks for a question, best first, each with a score."""
    chunks, vectors = load_index()
    query = embed([question], kind="query")[0]
    scores = vectors @ query          # cosine similarity, because all vectors are unit length
    best = np.argsort(scores)[::-1][:top]
    return [{**chunks[i], "score": round(float(scores[i]), 3)} for i in best]


def main():
    parser = argparse.ArgumentParser(description="Search the runbooks by meaning.")
    parser.add_argument("question", help="the question to search for")
    parser.add_argument("--top", type=int, default=3, help="how many chunks to return")
    args = parser.parse_args()

    try:
        results = search(args.question, args.top)
    except ollama.ResponseError as err:
        print(f"Ollama error: {err}. Is the model pulled? Try: ollama pull {EMBED_MODEL}", file=sys.stderr)
        return 2
    except ConnectionError:
        print("Cannot reach Ollama. Is it running?", file=sys.stderr)
        return 2

    for r in results:
        print(f"[{r['score']:.3f}] {r['source']} > {r['section']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())