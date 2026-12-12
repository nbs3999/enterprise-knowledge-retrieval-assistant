"""Visualise one question's journey through the pipeline: a flow diagram plus a detail card per step."""
import pandas as pd
import streamlit as st

from ui import graph_view, theme

SHORT = {"query": "Query", "dense": "Dense", "sparse": "BM25", "fusion": "Fusion", "guards": "Guards", "graph": "Graph",
         "gate": "Gate", "route": "Router", "generate": "LLM", "postcheck": "Cite check"}


def flow_html(trace: list[dict]) -> str:
    """Pipeline strip: one card per step. Border colour + icon = status, dashed = skipped, time shown under the name."""
    cards = []
    for i, s in enumerate(trace):
        st_ = s["status"]
        color = theme.STATUS.get(st_, theme.STATUS["done"])
        ms = f'<div class="fl-ms">{s["ms"]:.0f} ms</div>' if s.get("ms") else '<div class="fl-ms">&nbsp;</div>'
        dashed = "dashed" if st_ == "skipped" else "solid"
        dim = "opacity:.55;" if st_ == "skipped" else ""
        cards.append(f'<div class="fl-card" style="border:2px {dashed} {color};{dim}">'
                     f'<div class="fl-icon" style="color:{color}">{theme.STATUS_ICON.get(st_, "")}</div>'
                     f'<div class="fl-name">{SHORT.get(s["key"], s["key"])}</div>{ms}</div>')
        if i < len(trace) - 1:
            cards.append('<div class="fl-arrow">→</div>')
    return f'<div class="fl-row">{"".join(cards)}</div>'


def _hits_df(hits: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{"passage": h["chunk_id"].split("/")[-1], "section": h["heading"][:44], "score": h["score"],
                          "status": h.get("status") or ""} for h in hits])


def _bar(df: pd.DataFrame, col: str = "score", top: float = 1.0):
    return st.dataframe(df, hide_index=True, width="stretch",
                        column_config={col: st.column_config.ProgressColumn(col, min_value=0.0, max_value=top, format="%.3f")})


def render(trace: list[dict], resp, key: str) -> None:
    """Draw the flow diagram then one expander per executed step. `key` keeps widget keys unique."""
    st.markdown(flow_html(trace), unsafe_allow_html=True)
    legend = " ".join(theme.badge(f"{theme.STATUS_ICON[s]} {s}", c) for s, c in theme.STATUS.items())
    st.markdown(legend, unsafe_allow_html=True)

    by = {s["key"]: s for s in trace}
    for s in trace:
        k, d = s["key"], s["data"]
        icon = theme.STATUS_ICON.get(s["status"], "")
        ms = f" · {s['ms']:.0f} ms" if s.get("ms") else ""
        title = f"{icon}  {s['title']}{ms}"
        expanded = k in ("graph", "gate") and s["status"] != "skipped"
        with st.expander(title, expanded=expanded):
            if s["status"] == "skipped":
                st.caption(d.get("note") or "skipped")
                continue
            if k == "query":
                c1, c2, c3 = st.columns(3)
                c1.metric("Access tier", d["tier"])
                c2.metric("Requested", d["requested"].upper())
                c3.metric("Served by", d["served"].upper())
                st.markdown("**Graph entities found in the query**<br>" + theme.chips(d["entities"], "good"), unsafe_allow_html=True)
                st.markdown("**BM25 tokens**<br>" + theme.chips(d["bm25_tokens"]), unsafe_allow_html=True)
                for e in d["events"]:
                    st.warning(e)
            elif k in ("dense", "sparse"):
                st.caption("Cosine similarity over MiniLM embeddings (FAISS)." if k == "dense"
                           else "BM25 keyword score: exact codes like E503 match literally.")
                _bar(_hits_df(d["hits"]), top=max([h["score"] for h in d["hits"]] + [1.0]))
            elif k == "fusion":
                st.caption(f"Reciprocal rank fusion, k={d['rrf_k']}: score = Σ 1/(k + rank) over the dense and sparse rankings.")
                df = pd.DataFrame([{"passage": r["chunk_id"].split("/")[-1], "dense rank": r["dense_rank"],
                                    "bm25 rank": r["sparse_rank"], "RRF": r["rrf"], "status": r["status"] or ""} for r in d["rows"]])
                st.dataframe(df, hide_index=True, width="stretch",
                             column_config={"RRF": st.column_config.ProgressColumn("RRF", min_value=0, max_value=0.04, format="%.4f")})
            elif k == "guards":
                c1, c2, c3 = st.columns(3)
                c1.metric("Chunks hidden by access tier", d.get("access_removed", 0), help=f"tier {d.get('tier')}")
                c2.metric("Quarantined (injection)", len(d.get("quarantined", [])))
                c3.metric("Conflicts surfaced", len(d.get("conflicts", [])))
                for q in d.get("quarantined", []):
                    st.markdown(f'<span class="chip bad">quarantined</span> `{q["chunk_id"]}` — phrase **{q["phrase"]}**', unsafe_allow_html=True)
                for c in d.get("conflicts", []):
                    st.markdown(f'<span class="chip warn">conflict</span> `{c["stale"]}` is superseded by `{c["current"]}` on {c["codes"]}', unsafe_allow_html=True)
                if d.get("demoted_superseded"):
                    st.caption("Superseded passages ranked last: " + ", ".join(x.split("/")[-1] for x in d["demoted_superseded"]))
                if d.get("note"):
                    st.caption(d["note"])
            elif k == "graph":
                _graph_card(d, resp, key)
            elif k == "gate":
                c1, c2, c3 = st.columns(3)
                c1.metric("Confidence", d["confidence"])
                c2.metric("Cutoff (tuned)", d["cutoff"])
                c3.metric("Result", "PASS → answer" if d["passed"] else "BLOCK → “I don't know”")
                st.progress(min(max(d["confidence"], 0.0), 1.0), text=f"confidence {d['confidence']} vs cutoff {d['cutoff']}")
                if d["rows"]:
                    df = pd.DataFrame([{"passage": r["chunk_id"].split("/")[-1], "cosine": r["cosine"], "term coverage": r["coverage"],
                                        "confidence = 0.6·cos + 0.4·cov": r["score"]} for r in d["rows"]])
                    st.dataframe(df, hide_index=True, width="stretch")
            elif k == "route":
                c1, c2, c3 = st.columns(3)
                c1.metric("Complexity score", d["score"])
                c2.metric("Model tier", d["tier"].upper())
                c3.metric("Session spend", f"${d['spent']:.4f}")
                st.code(d["model"], language=None)
                st.markdown(theme.chips(d["reasons"] or ["simple query"], "warn" if d["tier"] == "strong" else "good"), unsafe_allow_html=True)
            elif k == "generate":
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Model", d["model"].split("/")[-1])
                c2.metric("Prompt tokens", d.get("prompt_tokens", "–"))
                c3.metric("Output tokens", d.get("completion_tokens", "–"))
                c4.metric("Cost", f"${d.get('cost_usd', 0):.4f}")
                for e in d.get("events", []):
                    st.warning(e)
                if d.get("prompt"):
                    with st.expander("Prompt sent to the model"):
                        st.code(d["system"], language=None)
                        st.code(d["prompt"], language=None)
            elif k == "postcheck":
                c1, c2, c3 = st.columns(3)
                c1.metric("Citations used", len(d["cited"]))
                c2.metric("Valid", len(d["valid"]))
                c3.metric("Outcome", "BLOCKED" if d["blocked_reason"] else "OK")
                if d["blocked_reason"]:
                    st.error(f"Answer withheld: {d['blocked_reason']}")
                st.caption("V2/V3 block any answer that has no valid [n] citation." if d["guarded"] else "V1 has no citation enforcement.")


def _graph_card(d: dict, resp, key: str) -> None:
    if d.get("failed"):
        st.error(f"Graph database failed: {d['failed']} — V3 degraded to V2 hybrid retrieval.")
        return
    if d.get("note"):
        st.info(d["note"])
        return
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Seed entities", len(d["seed_entities"]))
    c2.metric("Entities reached (≤2 hops)", len(d["hops"]))
    c3.metric("Facts used", len(d["facts"]))
    c4.metric("Passages added by graph", len(d["added"]))
    st.markdown("**Seeds** — from the query: " + theme.chips(d["from_query"], "good") + " from the best passage: " + theme.chips(d["from_best_chunk"]),
                unsafe_allow_html=True)
    graph_view.show_subgraph(d["facts"], d["hops"], d["seed_entities"], height=430, key=f"sub-{key}")
    if d["added"]:
        st.markdown("**Passages the graph added to the context**")
        st.dataframe(pd.DataFrame([{"passage": a["chunk_id"].split("/")[-1], "hop": a["hop"], "why": a["reason"]} for a in d["added"]]),
                     hide_index=True, width="stretch")
    if d["facts"]:
        st.markdown("**Facts (directed edges, each tied to its evidence passage)**")
        st.markdown("".join(f'<div class="fact">{f["s"]} <span class="p">—{f["p"]}→</span> {f["o"]} '
                            f'<span class="step-note">[{"direct" if f["hop"] == 0 else str(f["hop"]) + " hop away"} · {", ".join(e.split("/")[-1] for e in f["evidence"][:2])}]</span></div>'
                            for f in d["facts"]), unsafe_allow_html=True)
    with st.expander("Cypher executed (Ladybug)"):
        st.code(d["cypher"], language="cypher")


def step_summary(s: dict) -> str:
    """One-line description of what a step did (used by the chat timeline)."""
    k, d = s["key"], s["data"]
    if k == "query":
        ents = f" · entities: {', '.join(d['entities'][:4])}" if d.get("entities") else ""
        return f"tier {d['tier']} · served by {d['served'].upper()}{ents}"
    if k in ("dense", "sparse"):
        top = d["hits"][0] if d.get("hits") else None
        return f"top hit {top['chunk_id'].split('/')[-1]} ({top['score']})" if top else "no hits"
    if k == "fusion":
        return f"{len(d['rows'])} candidates fused with RRF (k={d['rrf_k']})"
    if k == "guards":
        return (f"{d.get('access_removed', 0)} hidden by tier · {len(d.get('quarantined', []))} quarantined · "
                f"{len(d.get('conflicts', []))} conflicts surfaced")
    if k == "graph":
        if d.get("failed"):
            return "graph database failed → degraded to hybrid retrieval"
        if d.get("note"):
            return d["note"]
        return (f"{len(d['seed_entities'])} seeds → {len(d['hops'])} entities → {len(d['facts'])} facts · "
                f"+{len(d['added'])} passages")
    if k == "gate":
        return f"confidence {d['confidence']} vs cutoff {d['cutoff']} → " + ("pass" if d["passed"] else "blocked, no LLM call")
    if k == "route":
        return f"{d['model'].split('/')[-1]} ({d['tier']}) — " + (", ".join(d["reasons"]) or "simple query")
    if k == "generate":
        return f"{d['model'].split('/')[-1]} · {d.get('prompt_tokens', '–')}→{d.get('completion_tokens', '–')} tokens · ${d.get('cost_usd', 0):.4f}"
    if k == "postcheck":
        return f"{len(d['valid'])} valid citation(s)" + (f" · blocked: {d['blocked_reason']}" if d["blocked_reason"] else "")
    return ""
