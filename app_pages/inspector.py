"""Pipeline inspector: follow one question through every step, on all three pipelines."""
import pandas as pd
import streamlit as st

from ui import pipeline_view, shared, theme

cp = shared.get_copilot()
ss = st.session_state
tier, use_llm, _ = shared.settings()

st.title("Pipeline inspector")
st.caption("Run one question on V1, V2 and V3 and see exactly where they differ — every retrieval, guard, graph, routing and generation step.")
iq = st.text_input("Question", shared.MULTI, key="iq")
b1, b2 = st.columns(2)
if b1.button("Run on V1 · V2 · V3", icon=":material/play_arrow:", type="primary", width="stretch"):
    with st.spinner("Running all three pipelines…"):
        ss.compare = {"query": iq, "resps": {v: cp.ask(iq, user_tier=tier, use_llm=use_llm, version=v) for v in ("v1", "v2", "v3")}}
if b2.button("Use the last chat answer", icon=":material/history:", width="stretch", disabled=not ss.history):
    last = ss.history[-1]["resp"]
    ss.compare = {"query": last.query, "resps": {last.version: last}}

cmp_ = ss.compare
if not cmp_:
    st.info("Run a question above, or open an answer from the chat with “Open in pipeline inspector”.", icon=":material/info:")
    st.stop()

st.markdown(f"**Question:** {cmp_['query']}")
rows = []
for v, r in cmp_["resps"].items():
    rows.append({"pipeline": v.upper(), "answered": r.answered, "confidence": r.confidence, "passages": len(r.sources),
                 "graph facts": len(r.facts), "top document": (r.sources[0]["source"].split("/")[-1] if r.sources else "—"),
                 "model": (r.model or "—").split("/")[-1], "ms": r.latency_ms["total"], "cost $": round(r.cost_usd, 4)})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", alt="Comparison of the three pipelines for this question")
pick = st.segmented_control("Inspect pipeline", [v.upper() for v in cmp_["resps"]], default=list(cmp_["resps"])[0].upper(), key="pick")
r = cmp_["resps"][(pick or list(cmp_["resps"])[0]).lower()]
left, right = st.columns([1.1, 1])
with left:
    st.subheader("Answer")
    st.markdown(r.answer)
    for e in r.events:
        st.warning(e)
with right:
    st.subheader("Cited passages")
    for s in r.sources:
        mark = ":material/check_circle:" if s["n"] in r.cited else ":material/radio_button_unchecked:"
        st.markdown(f"{mark} **[{s['n']}]** `{s['source'].split('/')[-1]}` › {s['heading'][:40]} · {s['score']}")
st.subheader("Pipeline")
pipeline_view.render(r.trace, r, key=f"insp-{r.version}")
