"""Offline tests for the knowledge graph, V3 (GraphRAG) retrieval, graph degradation and the pipeline trace."""
import pytest

from graph.entities import find_entities, kind_of
from graph.extract import extract_chunk
from graph.store import GraphStore
from rag import config
from rag.ingestion import Chunk
from rag.llm import LLMResult
from rag.pipeline import STEP_ORDER, Copilot
from reliability.failures import FAILURES
from reliability.rollback import VersionManager

MULTI_HOP = "Which firmware fixes the fan controller defect behind E503, and can I roll it back after a PSU firmware change?"


@pytest.fixture(scope="module")
def graph():
    return GraphStore()


@pytest.fixture(scope="module")
def cp(tmp_path_factory):
    def fake_chat(model, messages, **kw):
        return LLMResult("BMC firmware 3.4.0 fixes it [1].", model, 0.001, 10, 5)
    c = Copilot(chat=fake_chat, manager=VersionManager(tmp_path_factory.mktemp("s") / "v.json"), log=False)
    return c


@pytest.fixture(autouse=True)
def clean_failures():
    FAILURES.clear()
    yield
    FAILURES.clear()


# ---------------------------------------------------------------- entities / build
def test_entity_catalog():
    ents = find_entities("E503 on the X200 after BMC firmware 3.4.0 (ticket T-10421), see R7-DNS-02")
    assert {"E503", "X200", "Firmware 3.4.0", "T-10421", "R7-DNS-02", "BMC"} <= set(ents)
    assert "R7" not in ents          # the product pattern must not fire inside R7-DNS-02
    assert kind_of("E503") == "ErrorCode" and kind_of("T-10421") == "Ticket"


def test_graph_built_and_poisoned_chunk_excluded(graph):
    assert graph.stats["entities"] > 20 and graph.stats["relations"] > 40
    assert "faqs/faq-community-tips.md#0" in graph.stats["skipped_poisoned"]
    assert graph.q("MATCH (c:Chunk {id:'faqs/faq-community-tips.md#0'}) RETURN c.id") == []
    # no relation may be evidenced by the poisoned chunk
    assert graph.q("MATCH ()-[r:RELATES]->() WHERE r.evidence = 'faqs/faq-community-tips.md#0' RETURN r.predicate") == []


# ---------------------------------------------------------------- multi-hop traversal
def test_multi_hop_reaches_two_hops(graph):
    nb = graph.neighbourhood(["E503"], "L1", 2)
    assert nb["hops"]["Firmware 3.4.0"] == 1
    assert nb["hops"].get("Firmware rollback") == 2          # E503 -> ... -> rollback limitation needs two hops
    assert any(f["hops"] == 2 for f in nb["facts"])


def test_one_hop_limit_is_respected(graph):
    nb = graph.neighbourhood(["E503"], "L1", 1)
    assert max(nb["hops"].values()) == 1


def test_tier_filter_inside_traversal(graph):
    l1 = graph.subgraph_edges(list(graph.neighbourhood(["E503"], "L1", 2)["hops"]), "L1")
    l2 = graph.subgraph_edges(list(graph.neighbourhood(["E503"], "L2", 2)["hops"]), "L2")
    assert not any("restricted/" in e for f in l1 for e in f["evidence"])
    assert any("restricted/" in e for f in l2 for e in f["evidence"])


def test_superseded_evidence_not_traversed(graph):
    edges = graph.subgraph_edges(list(graph.neighbourhood(["E503"], "L1", 2)["hops"]), "L1")
    assert not any("rev1.0" in e for f in edges for e in f["evidence"])


def test_console_is_read_only(graph):
    cols, rows = graph.read_only("MATCH (e:Entity) RETURN count(*) AS n")
    assert cols == ["n"] and int(rows[0][0]) > 0
    for bad in ("CREATE (:Entity {id:'x'})", "MATCH (e:Entity) DELETE e", "DROP TABLE Entity"):
        with pytest.raises(ValueError):
            graph.read_only(bad)


# ---------------------------------------------------------------- extraction guards
def test_extraction_enforces_closed_vocabulary():
    def fake(model, messages, **kw):
        return LLMResult('[{"s":"E503","p":"FIXED_BY","o":"Firmware 3.4.0"},{"s":"E503","p":"MADE_UP","o":"Firmware 3.4.0"},'
                         '{"s":"Invented","p":"FIXED_BY","o":"E503"}]', model, 0, 0, 0)
    ch = Chunk("x#0", "x", "E503 fixed by firmware 3.4.0", "h", {})
    assert extract_chunk(ch, chat=fake) == [{"s": "E503", "p": "FIXED_BY", "o": "Firmware 3.4.0"}]


# ---------------------------------------------------------------- V3 retrieval
def test_v3_adds_graph_passages_on_multi_hop(cp):
    r3 = cp.retrievers["v3"]
    hits = r3.search(MULTI_HOP, 3, "L1")
    added = r3.trace["graph"]["added"]
    assert added and len(hits) > 3
    assert r3.facts and all(f["hop"] <= 1 for f in r3.facts)


def test_v3_equals_v2_when_no_entities(cp):
    h2 = cp.retrievers["v2"].search("Who won the football world cup?", 5, "L1")
    h3 = cp.retrievers["v3"].search("Who won the football world cup?", 5, "L1")
    assert [c.chunk_id for c, _ in h2] == [c.chunk_id for c, _ in h3]
    assert not cp.retrievers["v3"].trace["graph"]["added"]


def test_graph_never_raises_confidence(cp):
    r2 = cp.ask(MULTI_HOP, version="v2", use_llm=False)
    r3 = cp.ask(MULTI_HOP, version="v3", use_llm=False)
    assert r3.confidence == r2.confidence


def test_v3_never_leaks_restricted_to_l1(cp):
    r = cp.ask("E503 keeps recurring after firmware 3.4.0, who do I escalate to and what is the priority code?",
               version="v3", use_llm=False)
    assert not any("restricted/" in s["source"] for s in r.sources)
    assert not any("restricted/" in e for f in r.facts for e in f["evidence"])
    assert "escalations@vendor.example" not in r.answer


def test_facts_reach_the_prompt_with_citations(cp):
    sent = {}

    def spy(model, messages, **kw):
        sent["user"] = messages[1]["content"]
        return LLMResult("ok [1]", model, 0, 1, 1)
    c = Copilot(chat=spy, manager=cp.manager, log=False)
    c.ask(MULTI_HOP, version="v3")
    assert "Knowledge-graph facts" in sent["user"] and "(see passage [" in sent["user"]


# ---------------------------------------------------------------- resilience
def test_graph_down_degrades_to_v2_retrieval(cp):
    FAILURES.enable("graph:db", "error")
    r = cp.ask(MULTI_HOP, version="v3")
    assert r.version == "v3" and r.answered
    assert any("GRAPH DOWN" in n for n in r.notes)
    graph_step = next(s for s in r.trace if s["key"] == "graph")
    assert graph_step["status"] == "failed"


def test_v3_retriever_failure_falls_back_to_v2(cp):
    FAILURES.enable("retriever:v3", "error")
    r = cp.ask(MULTI_HOP, version="v3", use_llm=False)
    assert r.version == "v2" and r.requested_version == "v3"
    assert any("FALLBACK activated" in e for e in r.events)


def test_v3_and_v2_both_down_falls_back_to_v1(cp):
    FAILURES.enable("retriever:v3", "error")
    FAILURES.enable("retriever:v2", "error")
    r = cp.ask(MULTI_HOP, version="v3", use_llm=False)
    assert r.version == "v1"


def test_rollback_chain_v3_v2_v1(tmp_path):
    vm = VersionManager(tmp_path / "v.json")
    vm.promote("v3")
    assert vm.rollback() == "v2" and vm.rollback() == "v1"


# ---------------------------------------------------------------- trace
def test_trace_has_every_step_in_order(cp):
    r = cp.ask(MULTI_HOP, version="v3")
    assert [s["key"] for s in r.trace] == STEP_ORDER
    assert all(s["status"] == "done" for s in r.trace)


def test_trace_marks_v1_steps_skipped_and_gate_block(cp):
    r = cp.ask(MULTI_HOP, version="v1")
    status = {s["key"]: s["status"] for s in r.trace}
    assert status["sparse"] == status["fusion"] == status["graph"] == "skipped"
    off = cp.ask("Who won the football world cup?", version="v2")
    status = {s["key"]: s["status"] for s in off.trace}
    assert status["gate"] == "blocked" and status["generate"] == "skipped"


def test_cutoffs_exist_for_every_version():
    assert set(config.cutoffs()) >= {"v1", "v2", "v3"}
