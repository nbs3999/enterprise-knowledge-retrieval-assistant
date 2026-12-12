"""Interactive knowledge-graph rendering with pyvis (vis-network). Node colour AND shape encode the entity kind."""
import streamlit as st
from pyvis.network import Network

# kind -> (colour, shape). Colours: validated categorical dark palette slots; shapes give a second, non-colour encoding.
KINDS = {
    "ErrorCode": ("#eb6263", "diamond"),
    "Component": ("#338ced", "dot"),
    "Firmware": ("#00a888", "triangle"),
    "Ticket": ("#d28e05", "square"),
    "Procedure": ("#9887ef", "hexagon"),
    "Product": ("#e24d8b", "star"),
    "Policy": ("#0aac23", "box"),
}
PRED_COLOR = {"FIXED_BY": "#4fd9bd", "NOT_FIXED_BY": "#ff9b9c", "CAUSED_BY": "#f2c14e", "RESOLVED_BY": "#4fd9bd"}
OPTIONS = """{
  "interaction": {"hover": true, "tooltipDelay": 80, "navigationButtons": false},
  "physics": {"solver": "forceAtlas2Based", "forceAtlas2Based": {"gravitationalConstant": -60, "springLength": 120},
              "stabilization": {"iterations": 180}},
  "edges": {"smooth": {"type": "dynamic"}, "font": {"size": 10, "color": "#8b949e", "strokeWidth": 0, "align": "middle"}},
  "nodes": {"font": {"color": "#e6edf3", "size": 13}}
}"""


def _kind(entity: str) -> str:
    from graph.entities import kind_of
    return kind_of(entity)


def legend_html() -> str:
    return " ".join(f'<span class="badge" style="color:{c};border-color:{c}">{ {"diamond": "◆", "dot": "●", "triangle": "▲", "square": "■", "hexagon": "⬢", "star": "★", "box": "▬"}[s] } {k}</span>'
                    for k, (c, s) in KINDS.items())


def build_html(edges: list[dict], hops: dict[str, int] | None = None, seeds: list[str] | None = None,
               height: int = 520, extra_nodes: list[str] | None = None) -> str:
    """edges: [{s, p, o, evidence?}]. Seeds are drawn larger with a white ring; node size shrinks with hop distance."""
    hops, seeds = hops or {}, set(seeds or [])
    net = Network(height=f"{height}px", width="100%", bgcolor="#0d1117", font_color="#e6edf3", directed=True,
                  cdn_resources="in_line")
    net.set_options(OPTIONS)
    nodes = set(extra_nodes or [])
    for e in edges:
        nodes.update([e["s"], e["o"]])
    for n in sorted(nodes):
        color, shape = KINDS.get(_kind(n), ("#8b949e", "dot"))
        h = hops.get(n)
        size = 26 if n in seeds else (20 if h in (1, None) else 15)
        title = f"{n}  ({_kind(n)})" + (f"  · hop {h}" if h is not None else "")
        net.add_node(n, label=n, title=title, color={"background": color, "border": "#ffffff" if n in seeds else color},
                     borderWidth=4 if n in seeds else 1, shape=shape, size=size)
    for e in edges:
        ev = ", ".join(x.split("/")[-1] for x in e.get("evidence", [])[:3])
        net.add_edge(e["s"], e["o"], label=e["p"].lower().replace("_", " "), title=f"{e['s']} —{e['p']}→ {e['o']}\nevidence: {ev}",
                     color=PRED_COLOR.get(e["p"], "#6e7681"), width=2 if e["p"] in PRED_COLOR else 1, arrows="to")
    html = net.generate_html(notebook=False)
    # pyvis wraps the canvas in a white bordered card; make the page match the dark app.
    return html.replace("</head>", "<style>html,body{background:#0d1117!important;margin:0}.card{border:0!important;background:transparent!important;}"
                                   "#mynetwork{border:1px solid #30363d!important;border-radius:10px;}</style></head>")


def show(edges, hops=None, seeds=None, height=520, extra_nodes=None) -> None:
    # HTML is generated here from our own corpus-derived entities (never from user input).
    st.iframe(build_html(edges, hops, seeds, height, extra_nodes), height=height + 10)


def show_subgraph(facts, hops, seeds, height=430, key="") -> None:
    if not facts:
        st.caption("No relations to draw for this query.")
        return
    st.markdown(legend_html() + '  <span class="step-note">white ring = seed entity · tooltip shows hop distance and evidence</span>',
                unsafe_allow_html=True)
    show(facts, hops, seeds, height)
