"""Streamlit dashboard: AI Assistant · Knowledge Base · Evaluation · Reliability.

    streamlit run app.py
"""
import json
from pathlib import Path

import streamlit as st

from rag import config
from rag.pipeline import Copilot
from reliability.failures import FAILURES

st.set_page_config(page_title="IT Support Copilot", page_icon="🛠️", layout="wide")
EVAL_DIR = Path(__file__).parent / "evaluation"


@st.cache_resource(show_spinner="Building indexes…")
def get_copilot() -> Copilot:
    return Copilot()


cp = get_copilot()
if "history" not in st.session_state:
    st.session_state.history = []

# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("🛠️ IT Support Copilot")
    st.caption("Agent-facing RAG assistant for L1/L2 support engineers. A human reviews every answer before it is sent.")
    st.metric("Active pipeline", cp.manager.active.upper())
    tier = st.radio("Your access tier", ["L1", "L2"], help="Controls which documents may be retrieved.")
    use_llm = st.toggle("Use LLM generation", value=True, help="Off = extractive answer only (free).")
    st.metric("Session LLM spend", f"${cp.router.spent:.4f}")
    active_failures = FAILURES.active()
    if active_failures:
        st.warning("Injected failures: " + ", ".join(f"{k} ({v})" for k, v in active_failures.items()))

tab_chat, tab_kb, tab_eval, tab_rel = st.tabs(["💬 AI Assistant", "📚 Knowledge Base", "📊 Evaluation", "⚙️ Reliability"])

# ----------------------------------------------------------------------------- chat
with tab_chat:
    st.subheader("Ask the copilot")
    st.caption("Example: *How do I fix error E503 on a server?*")
    for turn in st.session_state.history:
        with st.chat_message("user"):
            st.write(turn["query"])
        with st.chat_message("assistant"):
            r = turn["resp"]
            st.markdown(r.answer)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Pipeline", r.version.upper())
            c2.metric("Confidence", f"{r.confidence} / cut {r.cutoff}")
            c3.metric("Latency", f"{r.latency_ms['total']:.0f} ms")
            c4.metric("Cost", f"${r.cost_usd:.4f}")
            if r.model:
                st.caption(f"Model: `{r.model}`  ·  Route: {r.route or 'n/a'}")
            for e in r.events:
                st.warning(e)
            for n in r.notes:
                (st.error if n.startswith("CONFLICT") else st.info)(n)
            with st.expander(f"Sources ({len(r.sources)})"):
                for s in r.sources:
                    flag = {"superseded": " 🟥 SUPERSEDED", "unverified": " 🟨 UNVERIFIED"}.get(s["status"], "")
                    cited = " ✅ cited" if s["n"] in r.cited else ""
                    st.markdown(f"**[{s['n']}]** `{s['source']}` › {s['heading']} — score {s['score']}{flag}{cited}")
                    st.code(s["text"][:500], language=None)

    if q := st.chat_input("Describe the customer's issue…"):
        with st.spinner("Retrieving and drafting…"):
            st.session_state.history.append({"query": q, "resp": cp.ask(q, user_tier=tier, use_llm=use_llm)})
        st.rerun()

# ----------------------------------------------------------------------------- knowledge base
with tab_kb:
    st.subheader("Corpus and chunks")
    chunks = cp.retrievers["v1"].chunks
    c1, c2, c3 = st.columns(3)
    c1.metric("Chunks", len(chunks))
    c2.metric("Documents", len({c.source for c in chunks}))
    c3.metric("Restricted (L2) chunks", sum(c.meta.get("access_tier") == "L2" for c in chunks))
    kb_q = st.text_input("Test a search (both pipelines side by side)")
    if kb_q:
        left, right = st.columns(2)
        for col, v in ((left, "v1"), (right, "v2")):
            col.markdown(f"**{v.upper()}**")
            hits = cp.retrievers[v].search(kb_q, config.TOP_K[v], tier)
            for ch, sc in hits:
                col.markdown(f"`{ch.source.split('/')[-1]}` › {ch.heading} — **{sc:.2f}** ({ch.meta.get('status')})")
            for n in cp.retrievers[v].notes:
                col.caption(n)
    st.dataframe([{"chunk_id": c.chunk_id, "type": c.meta.get("type"), "status": c.meta.get("status"),
                   "tier": c.meta.get("access_tier"), "heading": c.heading, "chars": len(c.text)} for c in chunks],
                 width="stretch")

# ----------------------------------------------------------------------------- evaluation
with tab_eval:
    st.subheader("V1 vs V2 on the golden set")
    shown = False
    for name, label in (("comparison_llm.md", "With LLM generation"), ("comparison_retrieval.md", "Retrieval + gate only")):
        p = EVAL_DIR / name
        if p.exists():
            st.markdown(f"**{label}**")
            st.markdown(p.read_text(encoding="utf-8").split("\n", 2)[2])
            shown = True
    if not shown:
        st.info("No results yet. Run `python -m evaluation.evaluate --version both [--llm]`.")
    rt = EVAL_DIR / "red_team_log.md"
    if rt.exists():
        with st.expander("Red-team log"):
            st.markdown(rt.read_text(encoding="utf-8"))
    tp = config.TUNED_PATH
    if tp.exists():
        with st.expander("Cutoff tuning (dev / held-out test)"):
            st.json(json.loads(tp.read_text(encoding="utf-8"))["report"])
    log = config.STATE_DIR / "queries.jsonl"
    if log.exists():
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()[-50:]]
        with st.expander(f"Live query log (last {len(rows)})"):
            st.dataframe([{"query": r["query"][:60], "version": r["version"], "model": r["model"], "answered": r["answered"],
                           "confidence": r["confidence"], "ms": r["latency_ms"].get("total"), "cost": r["cost_usd"]} for r in rows])

# ----------------------------------------------------------------------------- reliability
with tab_rel:
    st.subheader("Versioning and rollback")
    c1, c2, c3 = st.columns(3)
    c1.metric("Active", cp.manager.active.upper())
    if c2.button("⬆️ Promote V2"):
        cp.manager.promote("v2"); st.rerun()
    if c3.button("⏪ Roll back"):
        try:
            cp.manager.rollback(); st.rerun()
        except RuntimeError as e:
            st.error(str(e))
    st.caption("History: " + " → ".join(h["version"].upper() for h in cp.manager.history()))
    demo_q = st.text_input("Demo question", "What is the correct E503 procedure for the X200?")
    if st.button("Run on active version"):
        r = cp.ask(demo_q, user_tier=tier, use_llm=use_llm)
        st.write(f"**Served by {r.version.upper()}** · top sources:",
                 [(s['source'].split('/')[-1], s['status']) for s in r.sources[:3]])
        for e in r.events:
            st.warning(e)
        st.markdown(r.answer)

    st.divider()
    st.subheader("Fallback — simulate failures")
    cols = st.columns(4)
    if cols[0].button("💥 Break retriever V2"):
        FAILURES.enable("retriever:v2", "error"); st.rerun()
    if cols[1].button("⏱️ Time out strong model"):
        FAILURES.enable(f"llm:{config.MODEL_STRONG}", "timeout"); st.rerun()
    if cols[2].button("💥 Break ALL LLMs"):
        FAILURES.enable("llm:*", "error"); st.rerun()
    if cols[3].button("✅ Clear failures"):
        FAILURES.clear(); st.rerun()
    st.caption("Retriever chain: active version → other version. Generation chain: routed model → other model → extractive answer.")

    st.divider()
    st.subheader("Model router policy")
    st.markdown(
        f"- **Cheap:** `{config.MODEL_CHEAP}` · **Strong:** `{config.MODEL_STRONG}`\n"
        f"- Complexity score ≥ **{config.COMPLEXITY_THRESHOLD}** → strong. +1 long query, +1 multi-part, +1 reasoning keywords, "
        "+2 conflicting documents, +1 L2 tier, +1 borderline retrieval confidence.\n"
        f"- Spend ceiling **${config.SPEND_CEILING_USD:.2f}**: beyond it everything routes to the cheap model.")
    probe = st.text_input("Try a query", "Why does E503 keep recurring and compare old vs new procedure?")
    if probe:
        r = cp.ask(probe, user_tier=tier, use_llm=False)
        d = cp.router.route(probe, r.notes, tier, r.confidence, r.cutoff)
        st.info(d.explain())
