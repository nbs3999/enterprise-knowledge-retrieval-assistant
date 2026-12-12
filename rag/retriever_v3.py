"""V3: GraphRAG = V2 hybrid retrieval + multi-hop expansion over the knowledge graph.

Pipeline
  1. V2 hybrid search gives the seed chunks (status-aware, injection-quarantined, conflict-flagged).
  2. Seed entities = entities named in the query + error codes / firmware / tickets mentioned by the best seed chunk.
     (Products are excluded: hub nodes like X200 connect everything and add noise.)
  3. Multi-hop Cypher traversal (1-2 hops over RELATES edges, filtered by the user's access tier and edge status).
  4. Evidence chunks of the facts found, and chunks mentioning reached entities, are added (nearest hop first).
  5. The directed facts are returned so the generator can show them, each tied to its evidence passage.

The confidence gate is NOT affected by graph chunks: expansion can add context but can never rescue an off-topic query.
"""
import time

from graph.store import GraphStore
from rag import config
from rag.ingestion import Chunk
from rag.retriever_v2 import RetrieverV2
from reliability.failures import FAILURES

EXPAND_KINDS = {"ErrorCode", "Firmware", "Ticket"}
# Specific components worth expanding from. Generic hubs (PSU, BMC, Fan module, Factory reset...) are not: they connect
# unrelated topics and, in testing, dragged unrelated passages into R7 and off-topic queries.
EXPAND_COMPONENTS = {"Fan controller FC-7", "Backplane"}
MAX_GRAPH_CHUNKS = 3
MAX_FACTS = 12


class RetrieverV3(RetrieverV2):
    version = "v3"

    def __init__(self, chunks=None, vecs=None, graph: GraphStore | None = None):
        super().__init__(chunks, vecs)
        self.graph = graph or GraphStore(chunks=self.chunks)
        self.by_id = {c.chunk_id: i for i, c in enumerate(self.chunks)}

    def search(self, query: str, k: int = config.TOP_K["v3"], user_tier: str = "L1") -> list[tuple[Chunk, float]]:
        seeds = super().search(query, k, user_tier)
        trace = self.trace
        t0 = time.perf_counter()
        try:
            return self._expand(query, seeds, user_tier, trace, t0)
        except Exception as e:  # noqa: BLE001 — graph DB failure degrades V3 to plain V2 retrieval
            self.facts = []
            self.notes.append(f"GRAPH DOWN ({type(e).__name__}): degraded to V2 hybrid retrieval")
            trace["graph"] = {"failed": str(e)[:120], "seed_entities": [], "facts": [], "added": [], "hops": {},
                              "ms": round((time.perf_counter() - t0) * 1000, 1)}
            return seeds

    def _expand(self, query, seeds, user_tier, trace, t0):
        FAILURES.check("graph:db")

        q_entities = [e for e in self.graph.entities_in(query) if self._expandable(e)]
        best = next(((c, s) for c, s in seeds if c.meta.get("status") != "superseded"), None)
        chunk_entities = []
        # Only trust the best passage as a graph entry point when it clears the confidence cutoff.
        if best and best[1] >= config.cutoffs()["v2"]:
            chunk_entities = [e for e in self.graph.entities_in(best[0].text) if self._expandable(e)]
        seed_entities = list(dict.fromkeys(q_entities + chunk_entities))

        graph_trace = {"seed_entities": seed_entities, "from_query": q_entities, "from_best_chunk": chunk_entities,
                       "hops": {}, "facts": [], "paths": [], "added": [], "cypher": "", "stats": self.graph.stats}
        if not seed_entities:
            graph_trace["note"] = "no graph entities found in the query or the best passage; behaves like V2"
            trace["graph"] = {**graph_trace, "ms": round((time.perf_counter() - t0) * 1000, 1)}
            return seeds

        nb = self.graph.neighbourhood(seed_entities, user_tier, max_hops=2)
        edges = self.graph.subgraph_edges(list(nb["hops"]), user_tier)
        for e in edges:
            e["hop"] = min(nb["hops"].get(e["s"], 9), nb["hops"].get(e["o"], 9))
        edges.sort(key=lambda e: (e["hop"], e["s"], e["p"]))
        self.facts = [e for e in edges if e["hop"] <= 1][:MAX_FACTS]

        have = {c.chunk_id for c, _ in seeds}
        best_conf = max((s for _c, s in seeds), default=0.0)
        candidates: list[tuple[tuple, str, str]] = []   # (sort key, chunk_id, reason)
        for e in self.facts:
            for cid in e["evidence"]:
                candidates.append(((0, e["hop"], 0), cid, f"evidence of {e['s']} -{e['p']}-> {e['o']}"))
        specific = {e: h for e, h in nb["hops"].items() if self._expandable(e)}   # no hub-node mentions (X200, BMC, ...)
        for cid, hop, via in self.graph.chunks_for(specific, user_tier):
            candidates.append(((1, hop, -len(via)), cid, f"mentions {', '.join(via[:3])} (hop {hop})"))
        candidates.sort(key=lambda x: x[0])

        added = []
        for _key, cid, reason in candidates:
            i = self.by_id.get(cid)
            if i is None or cid in have or self.chunks[i].meta.get("status") == "superseded":
                continue
            have.add(cid)
            hop = _key[1]
            score = round(0.5 * best_conf / (1 + hop), 3)   # always below the best seed, never raises confidence
            added.append((self.chunks[i], score))
            graph_trace["added"].append({"chunk_id": cid, "heading": self.chunks[i].heading, "reason": reason, "hop": hop, "score": score})
            if len(added) == MAX_GRAPH_CHUNKS:
                break

        graph_trace.update(hops=nb["hops"], facts=self.facts, paths=nb["facts"][:20], cypher=nb["cypher"])
        trace["graph"] = {**graph_trace, "ms": round((time.perf_counter() - t0) * 1000, 1)}
        if added:
            self.notes.append(f"GRAPH: expanded {len(seed_entities)} seed entities over <=2 hops; added {len(added)} passages")
        return seeds + added

    @staticmethod
    def _expandable(entity: str) -> bool:
        from graph.entities import kind_of
        return kind_of(entity) in EXPAND_KINDS or entity in EXPAND_COMPONENTS
