"""Embedding wrapper. Default model is a small sentence-transformers model; swap via EMBED_MODEL env var."""
import os
from functools import lru_cache

import numpy as np

DEFAULT_MODEL = os.environ.get("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")


@lru_cache(maxsize=2)
def _load(model_name: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


def embed(texts: list[str], model_name: str = DEFAULT_MODEL) -> np.ndarray:
    """Return L2-normalised float32 embeddings, shape (n, dim). Normalised so inner product == cosine."""
    model = _load(model_name)
    vecs = model.encode(texts, convert_to_numpy=True, show_progress_bar=False, batch_size=32)
    vecs = vecs.astype("float32")
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.clip(norms, 1e-12, None)
