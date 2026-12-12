"""The Copilot: retrieval (versioned) -> confidence gate -> routed generation -> post-check.

Every step is recorded in `Response.trace` so the UI can visualise exactly what happened for a question.
Fallbacks: retriever ladder v3 -> v2 -> v1 (v1 -> v2), generation chain routed model -> other model -> extractive answer.
"""
import json
import time
from dataclasses import dataclass, field

from graph.store import GraphStore
from rag import config, generator, llm
from rag.embeddings import embed
from rag.ingestion import load_corpus
from rag.retriever_v1 import RetrieverV1
from rag.retriever_v2 import RetrieverV2, tokenize
from rag.retriever_v3 import RetrieverV3
from reliability.failures import FAILURES
from reliability.fallback import run_chain
from reliability.model_router import ModelRouter, RouteDecision
from reliability.rollback import VersionManager

LOG_PATH = config.STATE_DIR / "queries.jsonl"
LADDER = {"v3": ["v2", "v1"], "v2": ["v1"], "v1": ["v2"]}
STEP_ORDER = ["query", "dense", "sparse", "fusion", "guards", "graph", "gate", "route", "generate", "postcheck"]


@dataclass
class Response:
    query: str
    answer: str
    answered: bool
    version: str                      # version that actually served retrieval
    requested_version: str
    confidence: float
    cutoff: float
    sources: list[dict]               # retrieved passages that were put in front of the model, best first
    cited: list[int] = field(default_factory=list)
    model: str | None = None
    route: str | None = None
    notes: list[str] = field(default_factory=list)      # conflicts, quarantines
    events: list[str] = field(default_factory=list)     # fallback log
    cost_usd: float = 0.0
    latency_ms: dict = field(default_factory=dict)
    blocked_reason: str | None = None
    retrieved: list[str] = field(default_factory=list)  # distinct source docs returned by retrieval, best first
    facts: list[dict] = field(default_factory=list)     # graph facts (V3)
    trace: list[dict] = field(default_factory=list)     # ordered pipeline steps for visualisation

    def to_log(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "trace"}
        d["sources"] = [{"source": s["source"], "heading": s["heading"], "score": s["score"]} for s in self.sources]
        return d


def _step(key: str, title: str, status: str, ms: float | None = None, **data) -> dict:
    return {"key": key, "title": title, "status": status, "ms": ms, "data": data}


class Copilot:
    def __init__(self, chat=llm.chat, manager: VersionManager | None = None, router: ModelRouter | None = None,
                 log: bool = True):
        chunks = load_corpus()
        vecs = embed([c.text for c in chunks])
        self.graph = GraphStore(chunks=chunks)
        self.retrievers = {"v1": RetrieverV1(chunks, vecs), "v2": RetrieverV2(chunks, vecs),
                           "v3": RetrieverV3(chunks, vecs, self.graph)}
        self.manager = manager or VersionManager()
        self.router = router or ModelRouter()
        self.chat = chat
        self.log = log

    # ------------------------------------------------------------------ retrieval
    def _retrieve(self, version: str, query: str, tier: str):
        def attempt(v):
            def run():
                FAILURES.check(f"retriever:{v}")
                r = self.retrievers[v]
                hits = r.search(query, config.TOP_K[v], tier)
                return v, hits, list(r.notes), dict(r.trace), list(r.facts)
            return run
        candidates = [(f"retriever {v}", attempt(v)) for v in [version] + LADDER[version]]
        res = run_chain(candidates, config.RETRIEVER_TIMEOUT_S)
        served, hits, notes, rtrace, facts = res.value
        return served, hits, notes, rtrace, facts, res.events

    # ------------------------------------------------------------------ generation
    def _generate(self, query, hits, notes, facts, decision: RouteDecision, served: str):
        guarded = served != "v1"
        budget = config.CONTEXT_CHAR_BUDGET_V3 if served == "v3" else config.CONTEXT_CHAR_BUDGET
        messages, kept = generator.build_messages(query, hits, guarded, notes, facts, budget)

        def attempt(model):
            def run():
                FAILURES.check(f"llm:{model}")
                return self.chat(model, messages)
            return run

        other = self.router.strong if decision.model == self.router.cheap else self.router.cheap
        res = run_chain([(decision.model, attempt(decision.model)), (other, attempt(other))], config.LLM_TIMEOUT_S)
        result = res.value
        self.router.record_cost(result.cost_usd)
        return generator.check_answer(result.text, len(kept), guarded), kept, res.used, result, messages, res.events

    # ------------------------------------------------------------------ public API
    def ask(self, query: str, user_tier: str = "L1", version: str | None = None, use_llm: bool = True) -> Response:
        t0 = time.perf_counter()
        requested = version or self.manager.active
        events: list[str] = []
        served, hits, notes, rt, facts, ev = self._retrieve(requested, query, user_tier)
        events += ev
        t_ret = time.perf_counter()

        cutoff = config.cutoffs()[served]
        # Superseded chunks never count toward confidence: stale content alone must not trigger an answer.
        confidence = max((s for c, s in hits if c.meta.get("status") != "superseded"), default=0.0)
        sources = [{"n": i + 1, "chunk_id": c.chunk_id, "source": c.source, "heading": c.heading,
                    "score": round(s, 3), "status": c.meta.get("status"), "type": c.meta.get("type"),
                    "text": c.text} for i, (c, s) in enumerate(hits)]

        resp = Response(query=query, answer="", answered=False, version=served, requested_version=requested,
                        confidence=round(confidence, 3), cutoff=cutoff, sources=sources, notes=notes, events=events,
                        facts=facts)
        resp.retrieved = list(dict.fromkeys(s["source"] for s in sources))

        # ---- trace: retrieval steps
        trace = [_step("query", "Query & access", "fallback" if served != requested else "done",
                       round((t_ret - t0) * 1000, 1), query=query, tier=user_tier, requested=requested, served=served,
                       entities=self.graph.entities_in(query), bm25_tokens=tokenize(query), events=list(ev))]
        for key, title in (("dense", "Dense search (FAISS)"), ("sparse", "Sparse search (BM25)")):
            if key in rt:
                trace.append(_step(key, title, "done", rt[key].get("ms"), hits=rt[key]["hits"]))
            else:
                trace.append(_step(key, title, "skipped", note="not used by V1" if key == "sparse" else ""))
        if "fusion" in rt:
            trace.append(_step("fusion", "Hybrid fusion (RRF)", "done", None, **rt["fusion"]))
        else:
            trace.append(_step("fusion", "Hybrid fusion (RRF)", "skipped", note="V1 is dense-only"))
        trace.append(_step("guards", "Guards: access · status · injection", "done", None, **rt.get("guards", {})))
        if "graph" in rt:
            g = rt["graph"]
            trace.append(_step("graph", "Knowledge-graph expansion (multi-hop)", "failed" if g.get("failed") else "done",
                               g.get("ms"), **{k: v for k, v in g.items() if k != "ms"}))
        else:
            trace.append(_step("graph", "Knowledge-graph expansion (multi-hop)", "skipped", note="V3 only"))

        # ---- gate / route / generate
        gate_passed = bool(hits) and confidence >= cutoff
        trace.append(_step("gate", "Confidence gate", "done" if gate_passed else "blocked", 0.0, confidence=round(confidence, 3),
                           cutoff=cutoff, passed=gate_passed, rows=rt.get("confidence", [])))
        if not gate_passed:
            resp.answer = generator.IDK_TEXT
            resp.blocked_reason = "below confidence cutoff"
            trace += [_step("route", "Model router", "skipped", note="no LLM call: below cutoff"),
                      _step("generate", "LLM generation", "skipped", note="no LLM call: below cutoff"),
                      _step("postcheck", "Citation post-check", "skipped")]
        elif not use_llm:
            ans = generator.extractive_answer(hits)
            resp.answer, resp.answered, resp.cited = ans.text, True, ans.cited
            trace += [_step("route", "Model router", "skipped", note="LLM disabled"),
                      _step("generate", "LLM generation", "skipped", note="extractive answer (LLM disabled)"),
                      _step("postcheck", "Citation post-check", "skipped")]
        else:
            decision = self.router.route(query, notes, user_tier, confidence, cutoff)
            resp.route = decision.explain()
            trace.append(_step("route", "Model router", "done", 0.0, model=decision.model, tier=decision.tier,
                               score=decision.score, reasons=decision.reasons, spent=round(self.router.spent, 4)))
            tg = time.perf_counter()
            try:
                ans, kept, used_model, result, messages, ev = self._generate(query, hits, notes, facts, decision, served)
                events += ev
                resp.model, resp.cost_usd = used_model, result.cost_usd
                resp.answer, resp.answered, resp.cited = ans.text, ans.answered, ans.cited
                resp.blocked_reason = ans.blocked_reason
                if kept != [c for c, _ in hits]:  # budget trimmed passages: keep source numbering consistent
                    resp.sources = [s for s in sources if s["chunk_id"] in {c.chunk_id for c in kept}]
                    for n, s in enumerate(resp.sources, 1):
                        s["n"] = n
                trace.append(_step("generate", "LLM generation", "fallback" if ev else "done",
                                   round((time.perf_counter() - tg) * 1000, 1), model=used_model, planned=decision.model,
                                   prompt_tokens=result.prompt_tokens, completion_tokens=result.completion_tokens,
                                   cost_usd=result.cost_usd, system=messages[0]["content"], prompt=messages[1]["content"],
                                   raw_answer=result.text, events=list(ev), passages=len(kept)))
                valid = [n for n in ans.cited if 1 <= n <= len(kept)]
                trace.append(_step("postcheck", "Citation post-check", "blocked" if ans.blocked_reason else "done", 0.0,
                                   cited=ans.cited, valid=valid, answered=ans.answered, blocked_reason=ans.blocked_reason,
                                   guarded=served != "v1"))
            except RuntimeError as e:  # every model failed -> extractive last resort
                msg = f"all LLMs failed ({str(e)[:80]}); FALLBACK activated: extractive answer"
                events.append(msg)
                ans = generator.extractive_answer(hits)
                resp.model = "extractive (no LLM)"
                resp.answer, resp.answered, resp.cited = ans.text, True, ans.cited
                trace.append(_step("generate", "LLM generation", "fallback", round((time.perf_counter() - tg) * 1000, 1),
                                   model="extractive (no LLM)", planned=decision.model, events=[msg]))
                trace.append(_step("postcheck", "Citation post-check", "skipped", note="extractive answer is quotation"))

        t_end = time.perf_counter()
        resp.trace = trace
        resp.latency_ms = {"retrieval": round((t_ret - t0) * 1000, 1), "generation": round((t_end - t_ret) * 1000, 1),
                           "total": round((t_end - t0) * 1000, 1)}
        if self.log:
            self._log(resp)
        return resp

    def _log(self, resp: Response) -> None:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**resp.to_log(), "ts": time.time()}, default=str) + "\n")
