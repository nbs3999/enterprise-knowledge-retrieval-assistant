"""Headless, reproducible demo of the four graded reliability behaviours.

    python -m reliability.demo            # uses the real LLM (costs a few cents)
    python -m reliability.demo --no-llm   # retrieval-only demo, free

1. Versions   : the same question under V1 and V2 returns different retrieval.
2. Rollback   : promote V2, roll back to V1, retrieval visibly changes.
3. Fallback   : inject failures into the retriever and the LLMs; the system degrades instead of crashing.
4. Router     : a simple and a complex/risky query are routed to different models by the stated policy.
"""
import argparse

from rag import config
from rag.pipeline import Copilot
from reliability.failures import FAILURES

Q = "What is the correct E503 procedure for the X200?"


def show(title: str, r) -> None:
    print(f"  [{title}] served_by={r.version} model={r.model} answered={r.answered} conf={r.confidence}")
    print("     top sources:", [(s["source"].split("/")[-1], s["status"]) for s in r.sources[:3]])
    for n in r.notes:
        if n.startswith("CONFLICT"):
            print("     note:", n[:110])
    for e in r.events:
        print("     event:", e)
    print("     answer:", r.answer.replace("\n", " ")[:220])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    use_llm = not ap.parse_args().no_llm
    FAILURES.clear()
    cp = Copilot(log=False)
    cp.manager.promote("v2")

    print("\n=== 1. VERSIONS: same question, two pipelines")
    show("V1 dense", cp.ask(Q, version="v1", use_llm=use_llm))
    show("V2 hybrid", cp.ask(Q, version="v2", use_llm=use_llm))

    print("\n=== 2. ROLLBACK: V2 live -> rollback -> V1 live")
    print("  active before:", cp.manager.active)
    show("active=V2", cp.ask(Q, use_llm=use_llm))
    print("  >>> rollback:", cp.manager.rollback())
    show("active=V1", cp.ask(Q, use_llm=use_llm))
    cp.manager.promote("v2")
    print("  >>> re-promoted:", cp.manager.active)

    print("\n=== 3. FALLBACK: simulate failures")
    FAILURES.enable("retriever:v2", "error")
    print("  (a) primary retriever V2 fails ->")
    show("retriever down", cp.ask(Q, use_llm=use_llm))
    FAILURES.clear()
    if use_llm:
        FAILURES.enable(f"llm:{config.MODEL_STRONG}", "timeout")
        print("  (b) strong model times out ->")
        show("strong model timeout", cp.ask(Q))
        FAILURES.enable("llm:*", "error")
        print("  (c) every LLM fails ->")
        show("all LLMs down", cp.ask(Q))
    FAILURES.clear()

    print("\n=== 4. MODEL ROUTER: policy decides the model")
    for q in ["How do I factory reset the R7 router?", Q,
              "Why does E503 keep recurring and compare the old and new procedure?"]:
        r = cp.ask(q, use_llm=use_llm)
        d = cp.router.route(q, r.notes, "L1", r.confidence, r.cutoff)
        print(f"  {q[:70]!r}\n     -> {d.explain()}")


if __name__ == "__main__":
    main()
