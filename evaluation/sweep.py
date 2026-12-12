"""Retrieval-only hyperparameter sweep (free, no LLM): embedding model and top-k.

    EMBED_MODEL=sentence-transformers/all-MiniLM-L6-v2 python -m evaluation.sweep
    EMBED_MODEL=BAAI/bge-small-en-v1.5               python -m evaluation.sweep

Reports, per version and k: precision@k, recall@k, hit rate (answerable items), plus the lowest achievable
gate error (false-IDK rate + false-answer rate) over all cutoffs — a measure of how well the model's
confidence separates answerable from unanswerable questions. Results are appended to evaluation/sweep_results.jsonl.
"""
import json
import statistics
from pathlib import Path

from evaluation.evaluate import GOLDEN
from evaluation.tune_cutoff import best_cutoff, rates
from rag import config
from rag.embeddings import DEFAULT_MODEL, embed
from rag.ingestion import load_corpus
from rag.retriever_v1 import RetrieverV1
from rag.retriever_v2 import RetrieverV2

OUT = Path(__file__).resolve().parent / "sweep_results.jsonl"


def main():
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))["items"]
    chunks = load_corpus()
    vecs = embed([c.text for c in chunks])
    v1 = RetrieverV1(chunks, vecs)
    retrievers = {"v1": v1, "v2": RetrieverV2(chunks, vecs)}
    for name, r in retrievers.items():
        for k in (3, 4, 5, 8):
            p, rc, hit, evd = [], [], [], []
            for it in items:
                if not (it["answerable"] and it["expected_sources"]):
                    continue
                hits = r.search(it["question"], k, it.get("user_tier", "L1"))
                docs = list(dict.fromkeys(c.source for c, _ in hits))
                exp = set(it["expected_sources"])
                found = exp & set(docs)
                p.append(len(found) / len(docs) if docs else 0.0)
                rc.append(len(found) / len(exp))
                hit.append(bool(found))
                if it.get("evidence"):
                    blob = " ".join(c.text for c, _ in hits).lower()
                    evd.append(all(e.lower() in blob for e in it["evidence"]))
            scored = []
            for it in items:
                hits = r.search(it["question"], 5, it.get("user_tier", "L1"))
                scored.append((it, max((s for c, s in hits if c.meta.get("status") != "superseded"), default=0.0)))
            cut = best_cutoff(scored)
            row = {"embed_model": DEFAULT_MODEL, "version": name, "k": k, "precision": round(statistics.mean(p), 3),
                   "recall": round(statistics.mean(rc), 3), "hit_rate": round(statistics.mean(hit), 3),
                   "evidence_recall": round(statistics.mean(evd), 3),
                   "best_gate_error": rates(scored, cut)["error"], "best_cutoff": cut}
            print(json.dumps(row))
            with OUT.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
