"""IT Support Copilot — agent-facing RAG + GraphRAG for L1/L2 support engineers.

    streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="IT Support Copilot", page_icon=":material/support_agent:", layout="wide")

from ui import shared, theme  # noqa: E402  (after set_page_config)

theme.inject()
cp = shared.get_copilot()
shared.init_state()

pages = [
    st.Page("app_pages/chat.py", title="Chat", icon=":material/chat:", default=True),
    st.Page("app_pages/inspector.py", title="Pipeline inspector", icon=":material/timeline:"),
    st.Page("app_pages/knowledge_graph.py", title="Knowledge graph", icon=":material/hub:"),
    st.Page("app_pages/knowledge_base.py", title="Knowledge base", icon=":material/library_books:"),
    st.Page("app_pages/evaluation.py", title="Evaluation", icon=":material/analytics:"),
    st.Page("app_pages/reliability.py", title="Reliability", icon=":material/shield:"),
]
page = st.navigation(pages)
shared.sidebar(cp)
page.run()
