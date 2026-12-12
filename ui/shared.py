"""State and chrome shared by every page: the cached Copilot, session defaults, sidebar and example prompts."""
import streamlit as st

from rag.pipeline import Copilot
from reliability.failures import FAILURES
from ui import theme

MULTI = "Which firmware fixes the fan controller defect behind E503, and can I roll it back after a PSU firmware change?"
SUGGESTIONS = {
    ":blue[:material/dns:] Fix error E503 on a server": "How do I fix error E503 on a server?",
    ":orange[:material/rule:] Current E503 procedure (old vs new manual)": "What is the correct E503 procedure for the X200?",
    ":green[:material/account_tree:] Multi-hop: firmware fix and rollback": MULTI,
    ":violet[:material/confirmation_number:] Match a past ticket": "A customer's X200 showed E503 right after a fan swap. Which past ticket matches and what resolved it?",
    ":red[:material/router:] Router error R7-DNS-02": "R7-DNS-02 error on the router",
    ":gray[:material/help:] Out-of-scope question": "Who won the football world cup?",
}


@st.cache_resource(show_spinner="Building indexes and the knowledge graph…")
def get_copilot() -> Copilot:
    return Copilot()


def init_state() -> None:
    ss = st.session_state
    ss.setdefault("history", [])      # [{"query", "resp"}]
    ss.setdefault("compare", None)    # {"query", "resps": {version: Response}}


def settings() -> tuple[str, bool, str | None]:
    """(access tier, use LLM, pipeline override or None for the active version). Also guarantees session defaults."""
    init_state()
    ss = st.session_state
    pipe = ss.get("pipeline") or "Auto"
    return (ss.get("tier") or "L1"), bool(ss.get("use_llm", True)), (None if pipe == "Auto" else pipe.lower())


def sidebar(cp: Copilot) -> None:
    ss = st.session_state
    with st.sidebar:
        st.divider()
        if st.button("New chat", icon=":material/add:", width="stretch", type="primary"):
            ss.history = []
            st.rerun()
        recent = [t["query"] for t in ss.history][-6:][::-1]
        if recent:
            st.caption("Recent")
            for q in recent:
                st.caption(f":material/chat_bubble: {q[:48]}{'…' if len(q) > 48 else ''}")
        st.divider()
        st.segmented_control("Access tier", ["L1", "L2"], default="L1", key="tier",
                             help="Controls which documents and graph facts you may see. L2 can read the restricted runbook.")
        st.toggle("LLM generation", value=True, key="use_llm", help="Off = extractive answer only (free, no API calls).")
        active = cp.manager.active.upper()
        st.metric("Active pipeline", active, help="Change it in the Reliability page; override per chat with the picker above the chat.")
        st.metric("LLM spend this session", f"${cp.router.spent:.4f}")
        if FAILURES.active():
            st.warning("Injected failures:\n" + "\n".join(f"- {k} ({v})" for k, v in FAILURES.active().items()))
        st.caption(f"Graph: {cp.graph.stats['engine']} · {cp.graph.stats['entities']} entities · "
                   f"{cp.graph.stats['relations']} relations")
