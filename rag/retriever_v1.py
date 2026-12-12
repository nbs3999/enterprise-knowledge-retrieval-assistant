"""V1 baseline: dense retrieval over FAISS (inner product on normalised vectors = cosine).

V1 deliberately: ignores document status (current vs superseded), does no keyword matching and
has no prompt-injection guard. Those are exactly the behaviours V2 changes.
"""
import faiss
import numpy as np

from rag.embeddings import embed
from rag.ingestion import Chunk, load_corpus

ACCESS_LEVELS = {"L1": {"L1"}, "L2": {"L1", "L2"}}


class RetrieverV1:
    version = "v1"

    def __init__(self, chunks: list[Chunk] | None = None, vecs: np.ndarray | None = None):
        self.chunks = chunks if chunks is not None else load_corpus()
        self.vecs = vecs if vecs is not None else embed([c.text for c in self.chunks])
        self.index = faiss.IndexFlatIP(self.vecs.shape[1])
        self.index.add(self.vecs)
        self.notes: list[str] = []

    def dense(self, query: str, n: int, user_tier: str) -> list[tuple[int, float]]:
        """Return (chunk_index, cosine) for the best n chunks the tier may see."""
        allowed = ACCESS_LEVELS[user_tier]
        q = embed([query])
        scores, idxs = self.index.search(q, len(self.chunks))
        out = []
        for score, i in zip(scores[0], idxs[0]):
            if i >= 0 and self.chunks[i].meta.get("access_tier") in allowed:
                out.append((int(i), float(score)))
                if len(out) == n:
                    break
        return out

    def search(self, query: str, k: int = 5, user_tier: str = "L1") -> list[tuple[Chunk, float]]:
        """Return up to k (chunk, cosine) pairs, best first. Access filtering happens before ranking."""
        self.notes = []
        return [(self.chunks[i], s) for i, s in self.dense(query, k, user_tier)]
