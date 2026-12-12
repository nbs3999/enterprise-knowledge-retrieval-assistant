"""Corpus overview and side-by-side retrieval search."""
import pandas as pd
import streamlit as st

from rag import config
from ui import shared, theme

cp = shared.get_copilot()
tier, _, _ = shared.settings()
VCOL = theme.VERSION_COLORS

st.title("Knowledge base")
chunks = cp.retrievers["v1"].chunks
c1, c2, c3, c4 = st.columns(4)
c1.metric("Passages", len(chunks))
c2.metric("Documents", len({c.source for c in chunks}))
c3.metric("Restricted (L2)", sum(c.meta.get("access_tier") == "L2" for c in chunks))
c4.metric("Superseded", sum(c.meta.get("status") == "superseded" for c in chunks))
kb_q = st.text_input("Search all three pipelines side by side", placeholder="e.g. E503 fan controller")
if kb_q:
    for col, v in zip(st.columns(3), ("v1", "v2", "v3")):
        col.markdown(f"**{theme.badge(v.upper(), VCOL[v.upper()])}**", unsafe_allow_html=True)
        for ch, sc in cp.retrievers[v].search(kb_q, config.TOP_K[v], tier):
            status = ch.meta.get("status")
            tag = f" · {status}" if status not in ("current", "resolved") else ""
            col.markdown(f"`{ch.source.split('/')[-1]}` › {ch.heading[:34]} — **{sc:.2f}**{tag}")
st.dataframe(pd.DataFrame([{"passage": c.chunk_id, "type": c.meta.get("type"), "status": c.meta.get("status"),
                            "tier": c.meta.get("access_tier"), "section": c.heading, "chars": len(c.text)} for c in chunks]),
             hide_index=True, width="stretch", alt="All indexed passages with type, status and access tier")
