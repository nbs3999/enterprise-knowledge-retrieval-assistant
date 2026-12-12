"""Knowledge graph explorer (Ladybug, openCypher)."""
import pandas as pd
import streamlit as st

from ui import graph_view, shared, theme

cp = shared.get_copilot()
gs = cp.graph
tier, _, _ = shared.settings()

st.title("Knowledge graph")
m = st.columns(4)
m[0].metric("Entities", gs.stats["entities"])
m[1].metric("Relations", gs.stats["relations"])
m[2].metric("Passages linked", gs.stats["chunks"])
m[3].metric("Poisoned chunks excluded", len(gs.stats["skipped_poisoned"]))
st.caption("Built from structure (manifest, mentions, supersedes) plus LLM-extracted relations over a closed entity catalog and predicate "
           "list. Edges carry the access tier and status of the passage that evidences them.")
mode = st.segmented_control("View", ["Whole graph", "Multi-hop explorer", "Cypher console"], default="Whole graph", key="gmode") or "Whole graph"

if mode == "Whole graph":
    kinds = sorted({k for _e, k in gs.all_entities()})
    sel = st.pills("Entity kinds", kinds, selection_mode="multi", default=kinds)
    ent_kind = dict(gs.all_entities())
    edges = [e for e in gs.all_edges(tier) if ent_kind.get(e["s"]) in sel and ent_kind.get(e["o"]) in sel]
    st.markdown(graph_view.legend_html(), unsafe_allow_html=True)
    graph_view.show(edges, height=620)
    st.caption(f"{len(edges)} edges visible for tier {tier}. Hover a node or edge for details; drag to rearrange.")
elif mode == "Multi-hop explorer":
    ents = [e for e, k in gs.all_entities() if k != "Product"]
    c1, c2 = st.columns([2, 1])
    start = c1.multiselect("Start entities", ents, default=["E503"])
    hops = c2.slider("Max hops", 1, 3, 2)
    if start:
        nb = gs.neighbourhood(start, tier, hops)
        edges = gs.subgraph_edges(list(nb["hops"]), tier)
        for e in edges:
            e["hop"] = min(nb["hops"].get(e["s"], 9), nb["hops"].get(e["o"], 9))
        st.markdown(graph_view.legend_html() + ' <span class="step-note">white ring = start entity</span>', unsafe_allow_html=True)
        graph_view.show(edges, nb["hops"], start, height=560)
        st.markdown(f"**{len(nb['hops'])} entities reached** within {hops} hop(s) at tier {tier}")
        st.dataframe(pd.DataFrame([{"hops": f["hops"], "path": " → ".join(f["path"]), "predicates": " · ".join(f["predicates"]),
                                    "evidence": ", ".join(sorted({e.split('/')[-1] for e in f["evidence"]}))} for f in nb["facts"]]),
                     hide_index=True, width="stretch", alt="Multi-hop paths from the start entities")
        with st.expander("Cypher"):
            st.code(nb["cypher"], language="sql")
else:
    examples = {
        "Entities by kind": "MATCH (e:Entity) RETURN e.kind, count(*) AS n ORDER BY n DESC",
        "What fixes E503?": "MATCH (a:Entity {id:'E503'})-[r:RELATES]->(b:Entity) WHERE r.predicate = 'FIXED_BY' RETURN b.id, r.evidence",
        "2-hop from E503": "MATCH p=(a:Entity {id:'E503'})-[:RELATES*1..2]-(b:Entity) RETURN b.id, length(p) AS hops ORDER BY hops LIMIT 25",
        "Passages that mention firmware 3.4.0": "MATCH (c:Chunk)-[:MENTIONS]->(e:Entity {id:'Firmware 3.4.0'}) RETURN c.id, c.tier",
        "Superseded documents": "MATCH (new:Doc)-[:SUPERSEDES]->(old:Doc) RETURN new.id, old.id",
    }
    pick_q = st.selectbox("Example", list(examples))
    cypher = st.text_area("openCypher (read-only)", examples[pick_q], height=90)
    if st.button("Run query", icon=":material/play_arrow:"):
        try:
            cols_, rows_ = gs.read_only(cypher)
            st.dataframe(pd.DataFrame(rows_, columns=cols_), hide_index=True, width="stretch", alt="Cypher query result")
        except Exception as e:  # noqa: BLE001 — show any engine/validation error to the user
            st.error(str(e)[:300])
    st.caption("Write keywords (CREATE, DELETE, SET, …) are rejected. Tables: Doc, Chunk, Entity, IN_DOC, MENTIONS, RELATES, SUPERSEDES.")
