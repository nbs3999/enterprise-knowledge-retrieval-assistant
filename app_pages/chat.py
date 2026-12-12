"""Chat: the main copilot experience."""
import json
import re
import time

import streamlit as st

from rag import config
from ui import pipeline_view, shared, theme

cp = shared.get_copilot()
ss = st.session_state
tier, use_llm, version = shared.settings()
VBADGE = {"V1": "blue", "V2": "orange", "V3": "green"}
FEEDBACK_LOG = config.STATE_DIR / "feedback.jsonl"
ASSISTANT = ":material/support_agent:"


def stream_words(text: str):
    """Reveal an already-generated answer progressively (the LLM call itself is not streamed)."""
    for part in re.split(r"(\s+)", text):
        yield part
        time.sleep(0.004)


def save_feedback(n: int) -> None:
    rating = ss.get(f"fb{n}")
    if rating is None or n >= len(ss.history):
        return
    t = ss.history[n]
    FEEDBACK_LOG.parent.mkdir(parents=True, exist_ok=True)
    with FEEDBACK_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "query": t["query"], "version": t["resp"].version,
                            "answered": t["resp"].answered, "thumbs_up": bool(rating)}) + "\n")


def timeline(resp) -> None:
    """Executed steps as a vertical timeline (skipped steps are left out)."""
    for s in resp.trace:
        if s["status"] == "skipped":
            continue
        state = "error" if s["status"] in ("failed",) else "complete"
        ms = f" · {s['ms']:.0f} ms" if s.get("ms") else ""
        with st.status(f"{s['title']}{ms}", type="step", state=state):
            st.caption(pipeline_view.step_summary(s))


def footer(resp, n: int) -> None:
    with st.container(horizontal=True):
        st.badge(resp.version.upper(), icon=":material/hub:", color=VBADGE[resp.version.upper()])
        st.badge("answered" if resp.answered else "declined", icon=":material/check:" if resp.answered else ":material/block:",
                 color="green" if resp.answered else "orange")
        st.badge(f"confidence {resp.confidence}", color="gray")
        st.badge(f"{resp.latency_ms['total'] / 1000:.1f} s", icon=":material/timer:", color="gray")
        if resp.model:
            st.badge(resp.model.split("/")[-1], icon=":material/smart_toy:", color="gray")
        if resp.cost_usd:
            st.badge(f"${resp.cost_usd:.4f}", color="gray")
    for e in resp.events:
        st.warning(e, icon=":material/swap_horiz:")
    for note in resp.notes:
        if note.startswith("CONFLICT"):
            st.warning(note.split(": ", 1)[-1], title="Conflicting documents", icon=":material/difference:")
        elif note.startswith("GRAPH DOWN"):
            st.error(note, icon=":material/cloud_off:")
        elif note.startswith("GRAPH"):
            st.info(note, icon=":material/hub:")
        elif note.startswith("QUARANTINED"):
            st.info(note, icon=":material/shield:")
    with st.expander(f"Sources ({len(resp.sources)})", icon=":material/menu_book:"):
        for s in resp.sources:
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"**[{s['n']}]** `{s['source'].split('/')[-1]}` › {s['heading'][:46]}")
                    if s["n"] in resp.cited:
                        st.badge("cited", color="green")
                    if s["status"] == "superseded":
                        st.badge("superseded", color="red")
                    if s["status"] == "unverified":
                        st.badge("unverified", color="yellow")
                    st.caption(f"score {s['score']}")
                st.caption(s["text"][:320].replace("\n", " "))
    c1, c2 = st.columns([1, 3], vertical_alignment="center")
    c1.feedback("thumbs", key=f"fb{n}", on_change=save_feedback, args=(n,))
    if c2.button("Open in pipeline inspector", key=f"insp{n}", icon=":material/timeline:", type="tertiary"):
        ss.compare = {"query": resp.query, "resps": {resp.version: resp}}
        st.switch_page("app_pages/inspector.py")


def render_turn(n: int, turn: dict) -> None:
    resp = turn["resp"]
    with st.chat_message("user"):
        st.write(turn["query"])
    with st.chat_message("assistant", avatar=ASSISTANT):
        steps = [s for s in resp.trace if s["status"] != "skipped"]
        with st.status(f"Ran {len(steps)} steps · {resp.latency_ms['total'] / 1000:.1f} s", type="compact", state="complete"):
            timeline(resp)
        st.markdown(resp.answer)
        footer(resp, n)


# ----------------------------------------------------------------------------- header
top, pick = st.columns([3, 2], vertical_alignment="center")
top.caption(f"Pipeline: **{version.upper() if version else 'Auto → ' + cp.manager.active.upper()}** · tier **{tier}** · "
            f"{'LLM answers' if use_llm else 'extractive answers (no LLM)'}")
pick.segmented_control("Pipeline", ["Auto", "V1", "V2", "V3"], default="Auto", key="pipeline", label_visibility="collapsed",
                       help="Auto uses the active version (set on the Reliability page). V1 dense · V2 hybrid + guards · V3 GraphRAG.")

prompt = st.chat_input("Describe the customer's issue…", submit_mode="disable")

# ----------------------------------------------------------------------------- empty state
if not ss.history:
    st.space("small")
    st.title("How can I help with a support issue?")
    st.caption("Answers come from manuals, FAQs and historical tickets, always with citations — or “I don't know” when the "
               "documentation doesn't say. A human reviews every answer before it is sent to the customer.")
    picked_q = shared.sample_pick("empty")
    if picked_q:
        prompt = picked_q

if ss.history:
    with st.popover("Sample questions", icon=":material/lightbulb:"):
        popover_q = shared.sample_pick("pop")
        if popover_q:
            prompt = popover_q

# ----------------------------------------------------------------------------- history
for n, turn in enumerate(ss.history):
    render_turn(n, turn)

# ----------------------------------------------------------------------------- new turn
if prompt:
    n = len(ss.history)
    with st.chat_message("user"):
        st.write(prompt)
    with st.chat_message("assistant", avatar=ASSISTANT):
        with st.status(":shimmer[Thinking]", type="compact") as status:
            resp = cp.ask(prompt, user_tier=tier, use_llm=use_llm, version=version)
            timeline(resp)
            steps = [s for s in resp.trace if s["status"] != "skipped"]
            status.update(label=f"Ran {len(steps)} steps · {resp.latency_ms['total'] / 1000:.1f} s", state="complete")
        st.write_stream(stream_words(resp.answer))
        ss.history.append({"query": prompt, "resp": resp})
        footer(resp, n)
