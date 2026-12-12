"""Evaluation: V1 vs V2 vs V3 on the golden set, red-team log, cutoff tuning and live query log."""
import json

import altair as alt
import pandas as pd
import streamlit as st

from rag import config
from ui import theme

EVAL_DIR = config.ROOT / "evaluation"
VCOL = theme.VERSION_COLORS

st.title("Evaluation")
results = {}
for v in ("v1", "v2", "v3"):
    p = EVAL_DIR / f"results_{v}_llm.json"
    if p.exists():
        results[v.upper()] = json.loads(p.read_text(encoding="utf-8"))["summary"]

if not results:
    st.info("No results yet. Run `python -m evaluation.evaluate --version all --llm`.", icon=":material/info:")
else:
    quality = {"evidence_recall_chunk_level": "Evidence recall", "evidence_recall_multihop": "Multi-hop evidence",
               "groundedness": "Groundedness", "fact_recall": "Fact recall", "citation_accuracy": "Citation accuracy"}
    errors = {"false_idk_rate": "False “I don't know”", "false_answer_rate": "False answers", "hallucination_rate": "Hallucination"}

    def chart(metrics: dict, title: str):
        df = pd.DataFrame([{"metric": label, "pipeline": v, "value": s.get(k)} for k, label in metrics.items()
                           for v, s in results.items() if s.get(k) is not None])
        base = alt.Chart(df).encode(x=alt.X("metric:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=160)),
                                    xOffset="pipeline:N", y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1.05]), title=None))
        bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            color=alt.Color("pipeline:N", scale=alt.Scale(domain=list(VCOL), range=list(VCOL.values())),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["metric", "pipeline", alt.Tooltip("value:Q", format=".3f")])
        labels = base.mark_text(dy=-6, color=theme.TEXT, fontSize=11).encode(text=alt.Text("value:Q", format=".2f"))
        return (bars + labels).properties(height=300, title=title)

    c1, c2 = st.columns([1.6, 1])
    c1.altair_chart(chart(quality, "Quality: higher is better"), width="stretch")
    c2.altair_chart(chart(errors, "Errors: lower is better"), width="stretch")
    order = ["precision_at_k", "recall_at_k", "evidence_recall_chunk_level", "evidence_recall_multihop", "false_idk_rate",
             "false_answer_rate", "groundedness", "hallucination_rate", "fact_recall", "citation_accuracy", "latency_p95_ms",
             "cost_usd", "cutoff", "access_leaks"]
    st.dataframe(pd.DataFrame({v: {k: s.get(k) for k in order} for v, s in results.items()}), width="stretch",
                 alt="Metric table comparing V1, V2 and V3 on the golden set")
    st.caption("Groundedness and hallucination come from a single LLM judge (no human check). Small synthetic corpus: "
               "treat differences of a few points as noise.")

for tag, label in (("k2", "Stress test: only 2 seed passages"), ("k3", "Stress test: only 3 seed passages")):
    p = EVAL_DIR / f"comparison_retrieval_{tag}.md"
    if p.exists():
        with st.expander(label + " (retrieval only, free)", icon=":material/speed:"):
            st.markdown(p.read_text(encoding="utf-8").split("\n", 2)[2])

rt = EVAL_DIR / "red_team_log.md"
if rt.exists():
    with st.expander("Red-team log", icon=":material/security:"):
        st.markdown(rt.read_text(encoding="utf-8"))

if config.TUNED_PATH.exists():
    with st.expander("Cutoff tuning (dev split, then held-out test)", icon=":material/tune:"):
        st.json(json.loads(config.TUNED_PATH.read_text(encoding="utf-8"))["report"])

log = config.STATE_DIR / "queries.jsonl"
if log.exists():
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()[-50:]]
    with st.expander(f"Live query log (last {len(rows)})", icon=":material/receipt_long:"):
        st.dataframe(pd.DataFrame([{"query": r["query"][:60], "version": r["version"], "model": r["model"], "answered": r["answered"],
                                    "confidence": r["confidence"], "ms": r["latency_ms"].get("total"), "cost": r["cost_usd"]} for r in rows]),
                     hide_index=True, width="stretch", alt="Recent queries with version, model, answer status and cost")
