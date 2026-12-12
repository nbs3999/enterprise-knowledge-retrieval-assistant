"""Tune the per-version "I don't know" cutoff against the golden set, with a held-out check.

The golden set is split into dev / test (stratified by answerable vs unanswerable, alternating).
The cutoff is chosen on dev only, then reported on test, so the number is not just fitted to the items it is scored on.

Objective: minimise (false-IDK rate on answerable) + (false-answer rate on unanswerable), i.e. maximise balanced accuracy.
Ties are broken by taking the midpoint of the tied range (a more stable choice than an extreme edge).

    python -m evaluation.tune_cutoff            # prints tables and writes evaluation/tuned_params.json
    python -m evaluation.tune_cutoff --dry-run  # prints only
"""
import argparse
import json

from evaluation.evaluate import GOLDEN
from rag import config
from rag.pipeline import Copilot


def item_confidences(copilot: Copilot, version: str, items: list[dict]) -> list[tuple[dict, float]]:
    out = []
    for it in items:
        r = copilot.retrievers[version].search(it["question"], config.TOP_K[version], it.get("user_tier", "L1"))
        conf = max((s for c, s in r if c.meta.get("status") != "superseded"), default=0.0)
        out.append((it, conf))
    return out


def split(items: list[dict]) -> tuple[list[dict], list[dict]]:
    dev, test = [], []
    for answerable in (True, False):
        group = [i for i in items if i["answerable"] == answerable]
        dev += group[0::2]
        test += group[1::2]
    return dev, test


def rates(scored: list[tuple[dict, float]], cutoff: float) -> dict:
    ans = [c for it, c in scored if it["answerable"]]
    una = [c for it, c in scored if not it["answerable"]]
    false_idk = sum(c < cutoff for c in ans) / len(ans) if ans else 0.0
    false_answer = sum(c >= cutoff for c in una) / len(una) if una else 0.0
    return {"false_idk": round(false_idk, 3), "false_answer": round(false_answer, 3),
            "error": round(false_idk + false_answer, 3)}


def best_cutoff(scored: list[tuple[dict, float]]) -> float:
    cands = sorted({round(c, 3) for _, c in scored})
    grid = [(a + b) / 2 for a, b in zip(cands, cands[1:])] + [cands[0] - 0.01, cands[-1] + 0.01]
    errs = [(rates(scored, t)["error"], t) for t in sorted(grid)]
    best = min(e for e, _ in errs)
    tied = [t for e, t in errs if e == best]
    return round(tied[len(tied) // 2], 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))["items"]
    dev, test = split(items)
    cp = Copilot(log=False)
    result = {"cutoffs": {}, "report": {}, "split": {"dev": [i["id"] for i in dev], "test": [i["id"] for i in test]}}
    for v in ("v1", "v2", "v3"):
        sd, st = item_confidences(cp, v, dev), item_confidences(cp, v, test)
        cut = best_cutoff(sd)
        result["cutoffs"][v] = cut
        result["report"][v] = {"cutoff": cut, "dev": rates(sd, cut), "test": rates(st, cut),
                               "default_0.30_test": rates(st, 0.30)}
        print(v, json.dumps(result["report"][v]))
        for it, c in sorted(sd + st, key=lambda x: x[1]):
            print(f"   {it['id']} answerable={it['answerable']!s:5} conf={c:.3f}")
    if not args.dry_run:
        config.TUNED_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("wrote", config.TUNED_PATH)


if __name__ == "__main__":
    main()
