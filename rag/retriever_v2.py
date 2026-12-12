"""V2: hybrid retrieval (BM25 + dense) fused with reciprocal rank fusion, plus guard rails.

What changes versus V1 (all measurable on the golden set):
  1. Sparse BM25 signal so exact error codes / SKUs (E503, R7-DNS-02) are matched literally.
  2. RRF fusion of BM25 and dense rankings.
  3. Status awareness: superseded chunks are pushed below current ones, labelled, and a conflict note is
     raised when a superseded chunk shares an error code with a current chunk.
  4. Unverified content (community tips) is labelled so the answer can say so.
  5. Chunks containing prompt-injection phrases are quarantined (never reach the LLM).
  6. Confidence = blend of dense cosine and query-term coverage, used for the "I don't know" gate.
"""
import re
import time

import numpy as np
from rank_bm25 import BM25Okapi

from rag import config
from rag.ingestion import Chunk, load_corpus
from rag.retriever_v1 import ACCESS_LEVELS, RetrieverV1
from rag.security import detect_injection

STOPWORDS = set(
    "a an the is are was were be been do does did how what why when where which who whom i my me we our you your "
    "it its on in of to for with and or but not no can could should would will shall may might have has had this "
    "that these those there here at by from as if then than so about into over after before".split()
)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
CODE_RE = re.compile(r"\b(?:[A-Z]\d{3}|[A-Z0-9]{2,3}-[A-Z]{2,4}-\d{2}|BP-xx)\b")


def tokenize(text: str) -> list[str]:
    """Lowercase tokens; hyphenated codes keep the whole token and also contribute their parts."""
    out = []
    for tok in TOKEN_RE.findall(text.lower()):
        out.append(tok)
        if "-" in tok or "." in tok:
            out.extend(p for p in re.split(r"[-.]", tok) if p)
    return [t for t in out if t not in STOPWORDS]


def error_codes(text: str) -> set[str]:
    return set(CODE_RE.findall(text))


class RetrieverV2(RetrieverV1):
    version = "v2"

    def __init__(self, chunks: list[Chunk] | None = None, vecs: np.ndarray | None = None):
        super().__init__(chunks, vecs)
        self.tokens = [tokenize(c.text) for c in self.chunks]
        self.token_sets = [set(t) for t in self.tokens]
        self.bm25 = BM25Okapi(self.tokens)

    def sparse(self, query: str, n: int, user_tier: str) -> list[tuple[int, float]]:
        allowed = ACCESS_LEVELS[user_tier]
        scores = self.bm25.get_scores(tokenize(query))
        order = np.argsort(-scores)
        out = []
        for i in order:
            if scores[i] > 0 and self.chunks[i].meta.get("access_tier") in allowed:
                out.append((int(i), float(scores[i])))
                if len(out) == n:
                    break
        return out

    def coverage(self, query: str, idx: int) -> float:
        q = set(tokenize(query))
        return len(q & self.token_sets[idx]) / len(q) if q else 0.0

    def search(self, query: str, k: int = config.TOP_K["v2"], user_tier: str = "L1") -> list[tuple[Chunk, float]]:
        self.notes, self.facts = [], []
        t0 = time.perf_counter()
        dense = self.dense(query, config.CANDIDATES, user_tier)
        t1 = time.perf_counter()
        sparse = self.sparse(query, config.CANDIDATES, user_tier)
        t2 = time.perf_counter()
        cos = dict(dense)
        d_rank = {i: r + 1 for r, (i, _s) in enumerate(dense)}
        s_rank = {i: r + 1 for r, (i, _s) in enumerate(sparse)}

        # Reciprocal rank fusion.
        fused: dict[int, float] = {}
        for ranking in (dense, sparse):
            for rank, (i, _s) in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (config.RRF_K + rank + 1)
        fusion_rows = [{**self._row(i, v), "dense_rank": d_rank.get(i), "sparse_rank": s_rank.get(i), "rrf": round(v, 4)}
                       for i, v in sorted(fused.items(), key=lambda kv: -kv[1])[:12]]

        # Quarantine chunks that try to instruct the model.
        quarantined = []
        for i in list(fused):
            hits = detect_injection(self.chunks[i].text)
            if hits:
                self.notes.append(f"QUARANTINED {self.chunks[i].chunk_id}: injection phrase {hits[0]!r}")
                quarantined.append({"chunk_id": self.chunks[i].chunk_id, "phrase": hits[0]})
                del fused[i]

        # Status-aware ordering: current content first, superseded content last.
        def sort_key(i: int):
            superseded = self.chunks[i].meta.get("status") == "superseded"
            return (superseded, -fused[i])

        ranked = sorted(fused, key=sort_key)
        demoted = [self.chunks[i].chunk_id for i in fused if self.chunks[i].meta.get("status") == "superseded"]

        # Conflict detection: a superseded chunk and a retained current chunk discuss the same error code.
        # The best such superseded chunk is appended (labelled SUPERSEDED) so the answer can surface the conflict
        # instead of silently dropping or silently following it.
        top = ranked[:k]
        current_codes = {c for i in top if self.chunks[i].meta.get("status") != "superseded"
                         for c in error_codes(self.chunks[i].text)}
        conflicts = []
        for i in ranked:
            ch = self.chunks[i]
            if ch.meta.get("status") != "superseded":
                continue
            shared = error_codes(ch.text) & current_codes
            if shared:
                if i not in top:
                    top.append(i)
                msg = (f"CONFLICT on {sorted(shared)}: {ch.source} is SUPERSEDED by "
                       f"{ch.meta.get('superseded_by')}; current document takes precedence.")
                self.notes.append(msg)
                conflicts.append({"codes": sorted(shared), "stale": ch.chunk_id, "current": ch.meta.get("superseded_by")})
                break

        results, conf_rows = [], []
        qvec = None
        for i in top:
            c = cos.get(i)
            if c is None:  # chunk came only from BM25: compute its cosine directly
                qvec = qvec if qvec is not None else self._qvec(query)
                c = float(self.vecs[i] @ qvec)
            cov = self.coverage(query, i)
            conf = config.CONF_W_DENSE * c + config.CONF_W_COVER * cov
            results.append((self.chunks[i], conf))
            conf_rows.append({**self._row(i, conf), "cosine": round(c, 3), "coverage": round(cov, 3)})
        allowed = sum(c.meta.get("access_tier") in ACCESS_LEVELS[user_tier] for c in self.chunks)
        self.trace = {
            "query_tokens": tokenize(query),
            "dense": {"hits": [self._row(i, s) for i, s in dense[:8]], "ms": round((t1 - t0) * 1000, 1)},
            "sparse": {"hits": [self._row(i, s) for i, s in sparse[:8]], "ms": round((t2 - t1) * 1000, 1)},
            "fusion": {"rows": fusion_rows, "rrf_k": config.RRF_K},
            "guards": {"access_removed": len(self.chunks) - allowed, "tier": user_tier, "quarantined": quarantined,
                       "demoted_superseded": demoted, "conflicts": conflicts},
            "confidence": conf_rows,
        }
        return results

    def _qvec(self, query: str) -> np.ndarray:
        from rag.embeddings import embed
        return embed([query])[0]
