"""Headless, reproducible demo of the four graded reliability behaviours across V1 / V2 / V3.

    python -m reliability.demo            # uses the real LLM (costs a few cents)
    python -m reliability.demo --no-llm   # retrieval-only demo, free

1. Versions   : the same multi-hop question under V1 (dense), V2 (hybrid) and V3 (GraphRAG) retrieves different passages.
2. Rollback   : promote V3, roll back to V2, roll back to V1; retrieval visibly changes each time.
3. Fallback   : inject failures (V3 retriever, graph database, strong model, every LLM); the system degrades, not crashes.
4. Router     : a simple and a complex/risky query are routed to different models by the stated policy.
"""
import argparse

from rag import config
from rag.pipeline import Copilot
from reliability.failures import FAILURES

Q = "Which firmware fixes the fan controller defect behind E503, and can I roll it back after a PSU firmware change?"


def show(title: str, r) -> None:
    print(f"  [{title}] served_by={r.version} model={r.model} answered={r.answered} conf={r.confidence} facts={len(r.facts)}")
    print("     passages:", [(s["source"].split("/")[-1][:28], s["status"]) for s in r.sources[:6]])
    for n in r.notes:
        if n.startswith(("CONFLICT", "GRAPH")):
            print("     note:", n[:110])
    for e in r.events:
        print("     event:", e)
    print("     answer:", r.answer.replace("\n", " ")[:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    use_llm = not ap.parse_args().no_llm
    FAILURES.clear()
    cp = Copilot(log=False)
    cp.manager.promote("v2")

    print("\n=== 1. VERSIONS: same multi-hop question, three pipelines")
    for v, label in (("v1", "V1 dense"), ("v2", "V2 hybrid"), ("v3", "V3 GraphRAG")):
        show(label, cp.ask(Q, version=v, use_llm=use_llm))

    print("\n=== 2. ROLLBACK: V3 live -> V2 -> V1")
    print("  promoted:", cp.manager.promote("v3"))
    show("active=V3", cp.ask(Q, use_llm=use_llm))
    print("  >>> rollback:", cp.manager.rollback())
    show("active=V2", cp.ask(Q, use_llm=use_llm))
    print("  >>> rollback:", cp.manager.rollback())
    show("active=V1", cp.ask(Q, use_llm=use_llm))
    cp.manager.promote("v2")
    print("  >>> restored active:", cp.manager.active)

    print("\n=== 3. FALLBACK: simulate failures")
    FAILURES.enable("graph:db", "error")
    print("  (a) graph database down -> V3 degrades to V2-style retrieval")
    show("graph down", cp.ask(Q, version="v3", use_llm=use_llm))
    FAILURES.clear()
    FAILURES.enable("retriever:v3", "error")
    print("  (b) V3 retriever fails -> ladder V3 -> V2")
    show("V3 down", cp.ask(Q, version="v3", use_llm=use_llm))
    FAILURES.clear()
    if use_llm:
        FAILURES.enable(f"llm:{config.MODEL_STRONG}", "timeout")
        print("  (c) strong model times out -> cheap model")
        show("strong timeout", cp.ask(Q, version="v3"))
        FAILURES.enable("llm:*", "error")
        print("  (d) every LLM fails -> extractive answer")
        show("all LLMs down", cp.ask(Q, version="v3"))
    FAILURES.clear()

    print("\n=== 4. MODEL ROUTER: policy decides the model")
    for q in ["How do I factory reset the R7 router?", "What is the correct E503 procedure for the X200?", Q]:
        r = cp.ask(q, version="v3", use_llm=False)
        d = cp.router.route(q, r.notes, "L1", r.confidence, r.cutoff)
        print(f"  {q[:72]!r}\n     -> {d.explain()}")


if __name__ == "__main__":
    main()
