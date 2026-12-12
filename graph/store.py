"""Knowledge-graph store on Ladybug (maintained fork of KuzuDB — embedded, open-source, openCypher).

Schema
  (Chunk)-[:IN_DOC]->(Doc)   (Chunk)-[:MENTIONS]->(Entity)   (Doc)-[:SUPERSEDES]->(Doc)
  (Entity)-[:RELATES {predicate, evidence, tier, status}]->(Entity)

Every RELATES edge carries the access tier and status of the chunk that evidences it, so traversals can be
filtered: an L1 user never traverses an edge learned from an L2-only document.
"""
import os
import re
import shutil
from pathlib import Path

import ladybug as lb

from graph.entities import find_entities, kind_of
from graph.extract import load_cache
from rag import config
from rag.ingestion import Chunk, load_corpus, load_manifest
from rag.retriever_v1 import ACCESS_LEVELS
from rag.security import detect_injection

# In-memory by default (rebuilds in <1s from data/graph/triples.json): no stale WAL files, no lock clashes between the app and
# the evaluator, no disk use. Set GRAPH_DB_PATH to persist the database to a file.
DB_PATH = os.environ.get("GRAPH_DB_PATH", ":memory:")
_OPEN: dict = {}   # path -> open Database, so a path is never opened twice in one process
WRITE_WORDS = re.compile(r"\b(CREATE|DELETE|SET|MERGE|DROP|ALTER|COPY|REMOVE|INSTALL|LOAD|ATTACH|CALL)\b", re.I)

SCHEMA = [
    "CREATE NODE TABLE Doc(id STRING, type STRING, product STRING, status STRING, tier STRING, PRIMARY KEY(id))",
    "CREATE NODE TABLE Chunk(id STRING, heading STRING, doc STRING, status STRING, tier STRING, PRIMARY KEY(id))",
    "CREATE NODE TABLE Entity(id STRING, kind STRING, PRIMARY KEY(id))",
    "CREATE REL TABLE IN_DOC(FROM Chunk TO Doc)",
    "CREATE REL TABLE MENTIONS(FROM Chunk TO Entity)",
    "CREATE REL TABLE SUPERSEDES(FROM Doc TO Doc)",
    "CREATE REL TABLE RELATES(FROM Entity TO Entity, predicate STRING, evidence STRING, tier STRING, status STRING)",
]


def _rows(result) -> list[list]:
    out = []
    while result.has_next():
        out.append(result.get_next())
    return out


class GraphStore:
    def __init__(self, path: str = DB_PATH, chunks: list[Chunk] | None = None):
        self.path = path
        self.chunks = {c.chunk_id: c for c in (chunks if chunks is not None else load_corpus())}
        self.stats: dict = {}
        self._build()

    # ------------------------------------------------------------------ build
    def _build(self) -> None:
        if self.path != ":memory:":
            for suffix in ("", ".wal", ".shadow"):
                f = Path(self.path + suffix)
                shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # One open handle per file path per process: close any previous handle before reopening.
        # In-memory databases are independent objects; only file paths need the single-handle guard.
        if self.path != ":memory:":
            prev = _OPEN.pop(self.path, None)
            if prev is not None:
                try:
                    prev.close()
                except Exception:  # noqa: BLE001 — already closed
                    pass
        self.db = lb.Database(self.path)
        if self.path != ":memory:":
            _OPEN[self.path] = self.db
        self.conn = lb.Connection(self.db)
        for stmt in SCHEMA:
            self.conn.execute(stmt)

        manifest = load_manifest()
        triples = load_cache()
        entities: set[str] = set()
        skipped = []
        for doc, m in manifest.items():
            self.conn.execute("CREATE (:Doc {id:$i, type:$t, product:$p, status:$s, tier:$a})",
                              {"i": doc, "t": m["type"], "p": m.get("product", ""), "s": m["status"], "a": m["access_tier"]})
        for doc, m in manifest.items():
            if m.get("superseded_by"):
                self.conn.execute("MATCH (a:Doc {id:$a}), (b:Doc {id:$b}) CREATE (b)-[:SUPERSEDES]->(a)",
                                  {"a": doc, "b": m["superseded_by"]})
        for cid, ch in self.chunks.items():
            if detect_injection(ch.text):
                skipped.append(cid)  # poisoned chunks never enter the graph
                continue
            self.conn.execute("CREATE (:Chunk {id:$i, heading:$h, doc:$d, status:$s, tier:$a})",
                              {"i": cid, "h": ch.heading, "d": ch.source, "s": ch.meta.get("status", ""),
                               "a": ch.meta.get("access_tier", "L1")})
            self.conn.execute("MATCH (c:Chunk {id:$c}), (d:Doc {id:$d}) CREATE (c)-[:IN_DOC]->(d)", {"c": cid, "d": ch.source})
            ents = find_entities(ch.text)
            entities.update(ents)
            for e in ents:
                self.conn.execute("MERGE (:Entity {id:$i, kind:$k})", {"i": e, "k": kind_of(e)})
                self.conn.execute("MATCH (c:Chunk {id:$c}), (e:Entity {id:$e}) CREATE (c)-[:MENTIONS]->(e)", {"c": cid, "e": e})
        n_rel = 0
        for cid, tl in triples.items():
            ch = self.chunks.get(cid)
            if not ch or cid in skipped:
                continue
            for t in tl:
                self.conn.execute(
                    "MATCH (s:Entity {id:$s}), (o:Entity {id:$o}) CREATE (s)-[:RELATES {predicate:$p, evidence:$e, tier:$a, status:$st}]->(o)",
                    {"s": t["s"], "o": t["o"], "p": t["p"], "e": cid, "a": ch.meta.get("access_tier", "L1"),
                     "st": ch.meta.get("status", "")})
                n_rel += 1
        self.stats = {"docs": len(manifest), "chunks": len(self.chunks) - len(skipped), "entities": len(entities),
                      "relations": n_rel, "skipped_poisoned": skipped, "engine": f"ladybug {lb.__version__}"}

    # ------------------------------------------------------------------ queries
    def q(self, cypher: str, params: dict | None = None) -> list[list]:
        return _rows(self.conn.execute(cypher, params or {}))

    def entities_in(self, text: str) -> list[str]:
        known = {r[0] for r in self.q("MATCH (e:Entity) RETURN e.id")}
        return [e for e in find_entities(text) if e in known]

    def neighbourhood(self, seeds: list[str], tier: str = "L1", max_hops: int = 2) -> dict:
        """Multi-hop expansion from seed entities using variable-length Cypher paths.

        Only edges evidenced by chunks the tier may read, and not by superseded chunks, are traversed
        (the filter is applied inside the recursive pattern).
        """
        if not seeds:
            return {"hops": {}, "facts": [], "cypher": ""}
        tiers = sorted(ACCESS_LEVELS[tier])
        cypher = (f"MATCH p = (a:Entity)-[r:RELATES* 1..{max_hops} (e, n | WHERE e.tier IN $tiers AND e.status <> 'superseded' AND n.kind <> 'Product')]-(b:Entity) "
                  "WHERE a.id IN $seeds AND b.id <> a.id "
                  "RETURN a.id AS seed, b.id AS reached, length(p) AS hops, "
                  "properties(rels(p), 'predicate') AS predicates, properties(rels(p), 'evidence') AS evidence, "
                  "properties(nodes(p), 'id') AS path")
        rows = self.q(cypher, {"seeds": seeds, "tiers": tiers})
        hops: dict[str, int] = {s: 0 for s in seeds}
        facts, seen = [], set()
        for seed, reached, h, preds, evid, path in rows:
            hops[reached] = min(hops.get(reached, 99), h)
            key = (tuple(path), tuple(preds))
            if key in seen:
                continue
            seen.add(key)
            facts.append({"seed": seed, "reached": reached, "hops": h, "path": path, "predicates": preds, "evidence": evid})
        facts.sort(key=lambda f: (f["hops"], f["path"]))
        return {"hops": hops, "facts": facts, "cypher": cypher.replace("$seeds", str(seeds)).replace("$tiers", str(tiers))}

    def chunks_for(self, entity_hops: dict[str, int], tier: str = "L1") -> list[tuple[str, int, list[str]]]:
        """(chunk_id, best_hop, via_entities) for chunks mentioning any entity in the neighbourhood, tier-filtered."""
        if not entity_hops:
            return []
        tiers = sorted(ACCESS_LEVELS[tier])
        rows = self.q("MATCH (c:Chunk)-[:MENTIONS]->(e:Entity) WHERE e.id IN $ids AND c.tier IN $tiers RETURN c.id, e.id",
                      {"ids": list(entity_hops), "tiers": tiers})
        best: dict[str, tuple[int, list[str]]] = {}
        for cid, eid in rows:
            h = entity_hops[eid]
            cur = best.get(cid)
            if cur is None or h < cur[0]:
                best[cid] = (h, [eid])
            elif h == cur[0]:
                cur[1].append(eid)
        return sorted(((c, h, v) for c, (h, v) in best.items()), key=lambda x: (x[1], x[0]))

    def subgraph_edges(self, ids: list[str], tier: str = "L1") -> list[dict]:
        """Directed RELATES edges whose both endpoints are in `ids`, tier-filtered, superseded evidence excluded.
        Duplicate (s, p, o) edges evidenced by several chunks are merged."""
        if not ids:
            return []
        rows = self.q("MATCH (s:Entity)-[r:RELATES]->(o:Entity) WHERE s.id IN $ids AND o.id IN $ids AND r.tier IN $t "
                      "AND r.status <> 'superseded' RETURN s.id, r.predicate, o.id, r.evidence",
                      {"ids": ids, "t": sorted(ACCESS_LEVELS[tier])})
        merged: dict[tuple, dict] = {}
        for sid, p, oid, ev in rows:
            e = merged.setdefault((sid, p, oid), {"s": sid, "p": p, "o": oid, "evidence": []})
            if ev not in e["evidence"]:
                e["evidence"].append(ev)
        return list(merged.values())

    # ------------------------------------------------------------------ visualisation helpers
    def all_edges(self, tier: str = "L2") -> list[dict]:
        tiers = sorted(ACCESS_LEVELS[tier])
        rows = self.q("MATCH (s:Entity)-[r:RELATES]->(o:Entity) WHERE r.tier IN $t RETURN s.id, r.predicate, o.id, r.evidence, r.status",
                      {"t": tiers})
        return [{"s": s, "p": p, "o": o, "evidence": e, "status": st} for s, p, o, e, st in rows]

    def all_entities(self) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.q("MATCH (e:Entity) RETURN e.id, e.kind ORDER BY e.kind, e.id")]

    def read_only(self, cypher: str, limit: int = 200) -> tuple[list[str], list[list]]:
        """Run a user-supplied read-only Cypher query (console in the UI)."""
        if WRITE_WORDS.search(cypher):
            raise ValueError("read-only console: write/administrative keywords are not allowed")
        res = self.conn.execute(cypher)
        cols = res.get_column_names()
        rows = []
        while res.has_next() and len(rows) < limit:
            rows.append([str(x) for x in res.get_next()])
        return cols, rows
