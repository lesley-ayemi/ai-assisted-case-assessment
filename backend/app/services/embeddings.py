"""Sentence embeddings from a small model kept in the repo, so nothing is downloaded or sent away.

Runs on one CPU thread without PyTorch. See data/embeddings/README.md for the model's source.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL_DIR = Path(__file__).resolve().parents[2] / "data" / "embeddings"
MAX_TOKENS = 256  # the model's limit; longer text is cut


@lru_cache
def _model() -> tuple[Tokenizer, ort.InferenceSession]:
    tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tokenizer.no_padding()
    tokenizer.enable_truncation(MAX_TOKENS)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False  # keeps memory down on a small server
    session = ort.InferenceSession(
        str(MODEL_DIR / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def embed(texts: list[str]) -> np.ndarray:
    """One unit-length vector per text, so a dot product is their cosine similarity."""
    tokenizer, session = _model()
    vectors = []
    for text in texts:  # one at a time: no padding, and the result doesn't depend on the others
        ids = np.array([tokenizer.encode(text).ids], dtype=np.int64)
        hidden = session.run(
            None,
            {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)},
        )[0]
        vector = hidden[0].mean(axis=0)
        vectors.append(vector / np.linalg.norm(vector))
    return np.array(vectors, dtype=np.float32)
