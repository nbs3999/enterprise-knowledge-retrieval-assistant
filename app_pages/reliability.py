"""Versioning, rollback, failure simulation and the model-router policy."""
import streamlit as st

from rag import config
from reliability.failures import FAILURES
from ui import pipeline_view, shared, theme

cp = shared.get_copilot()
ss = st.session_state
tier, use_llm, _ = shared.settings()
VCOL = theme.VERSION_COLORS

st.title("Reliability")
st.subheader("Versioning and rollback")
c1, c2, c3, c4, c5 = st.columns(5, vertical_alignment="bottom")
c1.metric("Active", cp.manager.active.upper())
if c2.button("Promote V2", icon=":material/arrow_upward:", width="stretch"):
    cp.manager.promote("v2"); st.rerun()
if c3.button("Promote V3", icon=":material/hub:", width="stretch"):
    cp.manager.promote("v3"); st.rerun()
if c4.button("Roll back", icon=":material/undo:", width="stretch"):
    try:
        cp.manager.rollback(); st.rerun()
    except RuntimeError as e:
        st.error(str(e))
c5.caption("History: " + " → ".join(h["version"].upper() for h in cp.manager.history()))
demo_q = st.text_input("Demo question", shared.MULTI, key="demo_q")
if st.button("Run on the active version", icon=":material/play_arrow:", type="primary"):
    r = cp.ask(demo_q, user_tier=tier, use_llm=use_llm)
    ss.compare = {"query": demo_q, "resps": {r.version: r}}
    st.markdown(f"**Served by** {theme.badge(r.version.upper(), VCOL[r.version.upper()])} · passages: "
                + ", ".join(f"`{s['source'].split('/')[-1]}`" for s in r.sources[:4]), unsafe_allow_html=True)
    for e in r.events:
        st.warning(e)
    st.markdown(r.answer)
    pipeline_view.render(r.trace, r, key="rel")

st.divider()
st.subheader("Fallback: simulate failures")
cols = st.columns(5)
if cols[0].button("Break retriever V3", icon=":material/dangerous:", width="stretch"):
    FAILURES.enable("retriever:v3", "error"); st.rerun()
if cols[1].button("Graph DB down", icon=":material/cloud_off:", width="stretch"):
    FAILURES.enable("graph:db", "error"); st.rerun()
if cols[2].button("Time out strong model", icon=":material/timer_off:", width="stretch"):
    FAILURES.enable(f"llm:{config.MODEL_STRONG}", "timeout"); st.rerun()
if cols[3].button("Break all LLMs", icon=":material/dangerous:", width="stretch"):
    FAILURES.enable("llm:*", "error"); st.rerun()
if cols[4].button("Clear failures", icon=":material/check_circle:", width="stretch"):
    FAILURES.clear(); st.rerun()
st.caption("Retriever ladder: V3 → V2 → V1. Graph DB down → V3 degrades to V2 retrieval. Generation: routed model → other model → extractive answer.")

st.divider()
st.subheader("Model router policy")
st.markdown(
    f"- **Cheap:** `{config.MODEL_CHEAP}` · **Strong:** `{config.MODEL_STRONG}` (only Anthropic models are reachable with the provided key)\n"
    f"- Complexity score ≥ **{config.COMPLEXITY_THRESHOLD}** → strong. +1 long query, +1 multi-part, +1 reasoning keywords, "
    "+2 conflicting documents, +1 L2 tier, +1 borderline retrieval confidence.\n"
    f"- Spend ceiling **${config.SPEND_CEILING_USD:.2f}**: beyond it everything routes to the cheap model.")
probe = st.text_input("Try a query", "Why does E503 keep recurring and compare old vs new procedure?", key="probe")
if probe:
    r = cp.ask(probe, user_tier=tier, use_llm=False)
    d = cp.router.route(probe, r.notes, tier, r.confidence, r.cutoff)
    st.info(d.explain(), icon=":material/alt_route:")
