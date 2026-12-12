"""Dark theme, shared colours and small HTML helpers for the dashboard."""
import streamlit as st

# Validated categorical palette (dataviz skill, dark mode, surface #161b22): worst adjacent CVD dE 12.8, all >= 3:1 contrast.
VERSION_COLORS = {"V1": "#338ced", "V2": "#e76624", "V3": "#00a888"}
SURFACE = "#161b22"
BG = "#0d1117"
TEXT = "#e6edf3"
MUTED = "#8b949e"
STATUS = {"done": "#00a888", "fallback": "#d28e05", "blocked": "#eb6263", "failed": "#eb6263", "skipped": "#484f58"}
STATUS_ICON = {"done": "✓", "fallback": "⚠", "blocked": "⛔", "failed": "✕", "skipped": "–"}

CSS = f"""
<style>
.block-container {{ padding-top: 1.2rem; max-width: 1500px; }}
.hero {{ background: linear-gradient(120deg, #0f2a44 0%, #12372f 55%, #1d2733 100%); border: 1px solid #263445;
        border-radius: 14px; padding: 18px 24px; margin-bottom: 14px; }}
.hero h1 {{ margin: 0; font-size: 1.7rem; color: {TEXT}; }}
.hero p {{ margin: 4px 0 0 0; color: {MUTED}; font-size: .95rem; }}
.badge {{ display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem; font-weight: 600;
          border: 1px solid; margin-right: 6px; }}
.chip {{ display:inline-block; padding: 1px 9px; border-radius: 6px; font-size: .8rem; margin: 2px 4px 2px 0;
         background:#21262d; border:1px solid #30363d; color:{TEXT}; }}
.chip.warn {{ border-color:#d28e05; color:#f2c14e; }}
.chip.bad {{ border-color:#eb6263; color:#ff9b9c; }}
.chip.good {{ border-color:#00a888; color:#4fd9bd; }}
.step-note {{ color:{MUTED}; font-size:.85rem; }}
.fact {{ font-family: ui-monospace, monospace; font-size:.82rem; padding: 3px 0; }}
.fact .p {{ color:#d28e05; }}
.fl-row {{ display:flex; align-items:center; flex-wrap:wrap; gap:4px; margin: 6px 0 10px 0; }}
.fl-card {{ background:{SURFACE}; border-radius:10px; padding:6px 12px; min-width:74px; text-align:center; }}
.fl-icon {{ font-size:1rem; font-weight:700; line-height:1.1; }}
.fl-name {{ font-size:.82rem; font-weight:600; color:{TEXT}; }}
.fl-ms {{ font-size:.72rem; color:{MUTED}; }}
.fl-arrow {{ color:#6e7681; font-size:1.1rem; padding:0 2px; }}
div[data-testid="stMetric"] {{ background:{SURFACE}; border:1px solid #30363d; border-radius:10px; padding:8px 12px; }}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def badge(text: str, color: str) -> str:
    return f'<span class="badge" style="color:{color};border-color:{color}">{text}</span>'


def chips(items, kind: str = "") -> str:
    return "".join(f'<span class="chip {kind}">{i}</span>' for i in items) or '<span class="step-note">none</span>'
