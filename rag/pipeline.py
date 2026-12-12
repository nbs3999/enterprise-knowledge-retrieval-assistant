"""The Copilot: retrieval (versioned) -> confidence gate -> routed generation -> post-check, with fallbacks and logging."""
import json
import time
from dataclasses import dataclass, field

from rag import config, generator, llm
from rag.embeddings import embed
from rag.ingestion import load_corpus
from rag.retriever_v1 import RetrieverV1
from rag.retriever_v2 import RetrieverV2
from reliability.failures import FAILURES
from reliability.fallback import run_chain
from reliability.model_router import ModelRouter, RouteDecision
from reliability.rollback import VersionManager

LOG_PATH = config.STATE_DIR / "queries.jsonl"


@dataclass
class Response:
    query: str
    answer: str
    answered: bool
    version: str                      # version that actually served retrieval
    requested_version: str
    confidence: float
    cutoff: float
    sources: list[dict]               # retrieved chunks (all top-k), best first
    cited: list[int] = field(default_factory=list)
    model: str | None = None
    route: str | None = None
    notes: list[str] = field(default_factory=list)      # conflicts, quarantines
    events: list[str] = field(default_factory=list)     # fallback log
    cost_usd: float = 0.0
    latency_ms: dict = field(default_factory=dict)
    blocked_reason: str | None = None
    retrieved: list[str] = field(default_factory=list)  # distinct source docs in the top-k, best first

    def to_log(self) -> dict:
        d = self.__dict__.copy()
        d["sources"] = [{"source": s["source"], "heading": s["heading"], "score": s["score"]} for s in self.sources]
        return d


class Copilot:
    def __init__(self, chat=llm.chat, manager: VersionManager | None = None, router: ModelRouter | None = None,
                 log: bool = True):
        chunks = load_corpus()
        vecs = embed([c.text for c in chunks])
        self.retrievers = {"v1": RetrieverV1(chunks, vecs), "v2": RetrieverV2(chunks, vecs)}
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
                return v, hits, list(r.notes)
            return run
        other = "v1" if version == "v2" else "v2"
        res = run_chain([(f"retriever {version}", attempt(version)), (f"retriever {other}", attempt(other))],
                        config.RETRIEVER_TIMEOUT_S)
        served, hits, notes = res.value
        return served, hits, notes, res.events

    # ------------------------------------------------------------------ generation
    def _generate(self, query, hits, notes, decision: RouteDecision, guarded: bool):
        messages, kept = generator.build_messages(query, hits, guarded, notes)

        def attempt(model):
            def run():
                FAILURES.check(f"llm:{model}")
                return self.chat(model, messages)
            return run

        other = self.router.strong if decision.model == self.router.cheap else self.router.cheap
        res = run_chain([(decision.model, attempt(decision.model)), (other, attempt(other))], config.LLM_TIMEOUT_S)
        result = res.value
        self.router.record_cost(result.cost_usd)
        return generator.check_answer(result.text, len(kept), guarded), kept, res.used, result.cost_usd, res.events

    # ------------------------------------------------------------------ public API
    def ask(self, query: str, user_tier: str = "L1", version: str | None = None, use_llm: bool = True) -> Response:
        t0 = time.perf_counter()
        requested = version or self.manager.active
        events: list[str] = []
        served, hits, notes, ev = self._retrieve(requested, query, user_tier)
        events += ev
        t_ret = time.perf_counter()

        cutoff = config.cutoffs()[served]
        # Superseded chunks never count toward confidence: stale content alone must not trigger an answer.
        confidence = max((s for c, s in hits if c.meta.get("status") != "superseded"), default=0.0)
        guarded = served == "v2"
        sources = [{"n": i + 1, "chunk_id": c.chunk_id, "source": c.source, "heading": c.heading,
                    "score": round(s, 3), "status": c.meta.get("status"), "type": c.meta.get("type"),
                    "text": c.text} for i, (c, s) in enumerate(hits)]

        resp = Response(query=query, answer="", answered=False, version=served, requested_version=requested,
                        confidence=round(confidence, 3), cutoff=cutoff, sources=sources, notes=notes, events=events)

        resp.retrieved = list(dict.fromkeys(s["source"] for s in sources))

        if not hits or confidence < cutoff:
            resp.answer = generator.IDK_TEXT
            resp.blocked_reason = "below confidence cutoff"
        elif not use_llm:
            ans = generator.extractive_answer(hits)
            resp.answer, resp.answered, resp.cited = ans.text, True, ans.cited
        else:
            decision = self.router.route(query, notes, user_tier, confidence, cutoff)
            resp.route = decision.explain()
            try:
                ans, kept, used_model, cost, ev = self._generate(query, hits, notes, decision, guarded)
                events += ev
                resp.model, resp.cost_usd = used_model, cost
                resp.answer, resp.answered, resp.cited = ans.text, ans.answered, ans.cited
                resp.blocked_reason = ans.blocked_reason
                if kept != [c for c, _ in hits]:  # budget trimmed passages: re-map citation numbers to sources
                    resp.sources = [s for s in sources if s["chunk_id"] in {c.chunk_id for c in kept}]
            except RuntimeError as e:  # every model failed -> extractive last resort
                events.append(f"all LLMs failed ({str(e)[:80]}); FALLBACK activated: extractive answer")
                ans = generator.extractive_answer(hits)
                resp.model = "extractive (no LLM)"
                resp.answer, resp.answered, resp.cited = ans.text, True, ans.cited

        t_end = time.perf_counter()
        resp.latency_ms = {"retrieval": round((t_ret - t0) * 1000, 1), "generation": round((t_end - t_ret) * 1000, 1),
                           "total": round((t_end - t0) * 1000, 1)}
        if self.log:
            self._log(resp)
        return resp

    def _log(self, resp: Response) -> None:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**resp.to_log(), "ts": time.time()}) + "\n")
