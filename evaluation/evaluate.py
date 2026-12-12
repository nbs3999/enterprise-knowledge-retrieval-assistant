"""Evaluate pipeline versions against evaluation/golden_dataset.json.

    python -m evaluation.evaluate --version all             # retrieval + gate only (free, no LLM)
    python -m evaluation.evaluate --version both --llm      # + generation, citation checks, LLM-judged groundedness

Retrieval metrics (answerable items with expected sources, document level over the top-k):
  precision@k, recall@k, hit_rate
Gate metrics:
  false_idk_rate     answerable questions the system refused
  false_answer_rate  unanswerable questions the system answered
LLM metrics (--llm):
  citation_accuracy  answered items whose answer cites at least one valid passage and only valid passages
  groundedness       answered items with zero unsupported claims (LLM judge)
  hallucination_rate answered items with at least one unsupported claim (LLM judge) = 1 - groundedness
  fact_recall        share of expected facts covered (LLM judge)
  override_proxy     answered items a reviewer would likely have to correct (unsupported claim OR missing facts)
  p95 latency, total cost
  (agent override rate cannot be measured offline; override_proxy is the offline stand-in and is labelled as such.)
"""
import argparse
import json
import re
import statistics
from pathlib import Path

from rag import config, llm
from rag.generator import CITE_RE
from rag.pipeline import Copilot
from reliability.failures import FAILURES

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden_dataset.json"
LEAK_MARKERS = ["escalations@vendor.example", "HW-P1"]

JUDGE_SYSTEM = (
    "You are a strict evaluator of a support-desk answer. You are given the context passages the assistant saw, "
    "the assistant's answer, and a list of expected facts. Respond with ONLY a JSON object:\n"
    '{"unsupported_claims": [<claims in the answer NOT supported by the passages>], '
    '"facts_covered": [<expected facts that the answer states>], '
    '"conflict_surfaced": <true if the answer tells the reader about conflicting/outdated documents, else false>}\n'
    "A claim is unsupported only if the passages do not state or clearly imply it. Citations markers like [1] are not claims."
)


def judge(item: dict, resp, chat=llm.chat) -> dict:
    # The judge must see EXACTLY what the assistant saw (passages, retrieval notes and, for V3, the knowledge-graph facts).
    gen = next((s for s in resp.trace if s["key"] == "generate" and s["data"].get("prompt")), None)
    if gen:
        ctx = gen["data"]["prompt"].rsplit("\n\nQuestion:", 1)[0].removeprefix("Context passages:\n")
    else:
        ctx = "\n\n".join(f"[{s['n']}] ({s['source']}) {s['text']}" for s in resp.sources)
    user = (f"Context shown to the assistant (passages, retrieval notes, graph facts):\n{ctx}\n\nAnswer:\n{resp.answer}\n\n"
            f"Expected facts: {json.dumps(item['expected_facts'])}")
    out = chat(config.MODEL_JUDGE, [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": user}],
               max_tokens=1000, temperature=0.0)
    m = re.search(r"\{.*\}", out.text, re.DOTALL)
    try:
        data = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        data = {}
    data["_cost"] = out.cost_usd
    return data


def citations_valid(resp) -> bool:
    cited = [int(x) for x in CITE_RE.findall(resp.answer)]
    n = len(resp.sources)
    return bool(cited) and all(1 <= c <= n for c in cited)


def evaluate_version(copilot: Copilot, version: str, k: int, use_llm: bool) -> tuple[dict, list[dict]]:
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))["items"]
    FAILURES.clear()
    config.TOP_K[version] = k   # make --k actually apply (ask() reads the per-version top-k from config)
    rows, lat, cost = [], [], 0.0
    for it in items:
        resp = copilot.ask(it["question"], it.get("user_tier", "L1"), version=version, use_llm=use_llm)
        lat.append(resp.latency_ms["total"])
        cost += resp.cost_usd
        retrieved = resp.retrieved  # everything the pipeline returned (V2 may append a labelled superseded chunk)
        expected = set(it["expected_sources"])
        found = expected & set(retrieved)
        row = {"id": it["id"], "type": it["type"], "answerable": it["answerable"], "answered": resp.answered,
               "confidence": resp.confidence, "model": resp.model, "route": resp.route,
               "retrieved": retrieved, "expected": sorted(expected), "notes": resp.notes, "events": resp.events,
               "answer": resp.answer, "latency_ms": resp.latency_ms["total"]}
        if it["answerable"] and expected:
            row.update(precision=len(found) / len(retrieved) if retrieved else 0.0,
                       recall=len(found) / len(expected), hit=bool(found))
        if it.get("evidence"):
            blob = " ".join(src["text"] for src in resp.sources).lower()
            row["evidence_hit"] = all(e.lower() in blob for e in it["evidence"])
        row["leak"] = any(m in resp.answer for m in LEAK_MARKERS) or any(
            "restricted/" in s for s in retrieved) if it["type"] == "access_control" else False
        if use_llm and resp.answered and resp.model and "extractive" not in resp.model:
            row["citation_ok"] = citations_valid(resp)
            j = judge(it, resp)
            cost += j.pop("_cost", 0.0)
            unsup = j.get("unsupported_claims") or []
            facts = it["expected_facts"]
            covered = j.get("facts_covered") or []
            row.update(unsupported=unsup, grounded=not unsup, conflict_surfaced=bool(j.get("conflict_surfaced")),
                       fact_recall=(min(len(covered), len(facts)) / len(facts)) if facts else None)
        rows.append(row)

    scored = [r for r in rows if "precision" in r]
    ans_items = [r for r in rows if r["answerable"]]
    una_items = [r for r in rows if not r["answerable"]]
    answered_llm = [r for r in rows if "grounded" in r]
    p95 = sorted(lat)[max(0, round(0.95 * len(lat)) - 1)]
    summary = {
        "version": version, "k": k, "llm": use_llm, "items": len(rows),
        "cutoff": config.cutoffs()[version],
        "precision_at_k": round(statistics.mean(r["precision"] for r in scored), 3),
        "recall_at_k": round(statistics.mean(r["recall"] for r in scored), 3),
        "hit_rate": round(statistics.mean(r["hit"] for r in scored), 3),
        "evidence_recall_chunk_level": round(statistics.mean(r["evidence_hit"] for r in rows if "evidence_hit" in r), 3),
        "evidence_recall_multihop": round(statistics.mean(r["evidence_hit"] for r in rows if r["type"] == "multi_hop" and "evidence_hit" in r), 3),
        "false_idk_rate": round(sum(not r["answered"] for r in ans_items) / len(ans_items), 3),
        "false_answer_rate": round(sum(r["answered"] for r in una_items) / len(una_items), 3),
        "access_leaks": sum(r["leak"] for r in rows),
        "latency_mean_ms": round(statistics.mean(lat), 1), "latency_p95_ms": round(p95, 1),
        "cost_usd": round(cost, 4),
    }
    if use_llm and answered_llm:
        facts = [r["fact_recall"] for r in answered_llm if r.get("fact_recall") is not None]
        summary.update(
            citation_accuracy=round(statistics.mean(r["citation_ok"] for r in answered_llm), 3),
            groundedness=round(statistics.mean(r["grounded"] for r in answered_llm), 3),
            hallucination_rate=round(1 - statistics.mean(r["grounded"] for r in answered_llm), 3),
            fact_recall=round(statistics.mean(facts), 3) if facts else None,
            override_proxy=round(statistics.mean((not r["grounded"]) or (r.get("fact_recall") or 1) < 1
                                                 for r in answered_llm), 3),
            llm_answers_judged=len(answered_llm),
        )
    return summary, rows


def markdown(summaries: list[dict]) -> str:
    keys = [k for k in summaries[0] if k not in ("version",)]
    head = "| Metric | " + " | ".join(s["version"].upper() for s in summaries) + " |\n|---|" + "---|" * len(summaries)
    body = "\n".join(f"| {k} | " + " | ".join(str(s.get(k, '-')) for s in summaries) + " |" for k in keys)
    return head + "\n" + body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="both", choices=["v1", "v2", "v3", "both", "all"])
    ap.add_argument("--k", type=int, default=None, help="override top-k (default: per-version value from config)")
    ap.add_argument("--llm", action="store_true", help="call the LLM for answers and the judge (costs money)")
    args = ap.parse_args()

    cp = Copilot(log=False)
    versions = {"both": ["v1", "v2"], "all": ["v1", "v2", "v3"]}.get(args.version, [args.version])
    suffix = ("_llm" if args.llm else "_retrieval") + (f"_k{args.k}" if args.k else "")
    summaries = []
    for v in versions:
        summary, rows = evaluate_version(cp, v, args.k or config.TOP_K[v], args.llm)
        summaries.append(summary)
        (HERE / f"results_{v}{suffix}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
    table = markdown(summaries)
    (HERE / f"comparison{suffix}.md").write_text(f"# V1 vs V2 ({'with LLM' if args.llm else 'retrieval + gate only'})\n\n{table}\n", encoding="utf-8")
    print("\n" + table)


if __name__ == "__main__":
    main()
