"""Embed every section in sections.json, so the server only has to embed the client's words.

Run from backend/ after changing the corpus:  .venv/bin/python scripts/embed_legislation.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.embeddings import embed
from app.services.legal_search import VECTORS_PATH, corpus_digest, load_provisions


def main():
    provisions = load_provisions()
    vectors = embed([f"{p.act}. {p.title}. {p.text}" for p in provisions])
    np.savez_compressed(
        VECTORS_PATH, ids=[p.id for p in provisions], vectors=vectors, corpus=corpus_digest()
    )
    print(f"Saved {len(provisions)} vectors to {VECTORS_PATH}")


if __name__ == "__main__":
    main()
