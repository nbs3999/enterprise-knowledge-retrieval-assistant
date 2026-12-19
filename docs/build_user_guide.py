"""Builds docs/UI_User_Guide.docx from docs/screenshots/*.png. Run: python docs/build_user_guide.py"""
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt

D = Path(__file__).parent
S = D / "screenshots"
doc = Document()
doc.styles["Normal"].font.name = "Calibri"
doc.styles["Normal"].font.size = Pt(11)

def h(t, l=1): doc.add_heading(t, l)
def p(t): doc.add_paragraph(t)
def b(t): doc.add_paragraph(t, style="List Bullet")
def code(t):
    para = doc.add_paragraph(); r = para.add_run(t); r.font.name = "Consolas"; r.font.size = Pt(10)
def img(name, cap):
    doc.add_picture(str(S / name), width=Inches(6.3))
    c = doc.add_paragraph(cap); c.runs[0].italic = True
def table(rows, header):
    t = doc.add_table(rows=1, cols=len(header)); t.style = "Light Grid Accent 1"
    for i, x in enumerate(header): t.rows[0].cells[i].text = x
    for r in rows:
        cells = t.add_row().cells
        for i, x in enumerate(r): cells[i].text = x

doc.add_heading("IT Support Copilot: UI User Guide", 0)
p("Enterprise Knowledge Retrieval Assistant. A copilot for L1/L2 support engineers that answers from manuals, FAQs and "
  "historical tickets, with citations, and says \"I don't know\" when the documents do not cover the question. "
  "A human engineer reviews every answer before it reaches a customer.")

h("1. Running the UI")
p("Setup (once):")
code("pip install -r requirements.txt")
code("echo 'OPENROUTER_API_KEY=your-key' > .env     # optional, only needed for LLM answers")
p("Start the app:")
code("streamlit run app.py")
p("Streamlit prints a local URL (default http://localhost:8501). Open it in a browser.")
b("Without an API key the app still works: turn the sidebar toggle \"LLM generation\" off. You then get free, extractive answers "
  "(the best passages quoted with citations). If the key is missing while the toggle is on, the answer is labelled "
  "\"Extractive fallback — LLM unavailable\".")
b("Everything below also runs headless: python -m pytest tests -q, python -m evaluation.evaluate --version all, "
  "python -m reliability.demo --no-llm, python -m evaluation.red_team.")
b("Port busy? streamlit run app.py --server.port 8765.")

h("2. Sidebar controls (on every page)")
table([
    ["Page list", "Chat, Pipeline inspector, Knowledge graph, Knowledge base, Evaluation, Reliability."],
    ["New chat", "Clears the conversation."],
    ["Access tier L1 / L2", "L1 cannot see restricted documents or graph facts. L2 can read the restricted runbook. Ask the same question under both to see access control working."],
    ["LLM generation", "On = Claude writes the answer (costs a little). Off = extractive answer only, free."],
    ["Active pipeline", "The version used by default (V1, V2 or V3). Changed on the Reliability page."],
    ["LLM spend this session", "Running dollar total. The router stops using the strong model above $0.50."],
    ["Graph line", "Size of the knowledge graph (entities and relations)."],
    ["Injected failures box", "Appears only when you have simulated failures on the Reliability page."],
], ["Control", "What it does"])

h("3. Chat")
img("01_chat_home.png", "Chat home: sample-question groups and the input box.")
p("How to use it:")
b("Type the customer's issue in the box at the bottom (for example \"How do I fix error E503 on a server?\") or click a sample question. "
  "The sample groups (Quick facts, Error codes, Paraphrased, Multi-hop, Stale and conflicting documents, Access control, Edge cases) "
  "are also golden-set questions, so you can check each result against the metrics.")
b("The picker above the chat overrides the pipeline version for this chat only.")
img("02_chat_answer.png", "An answered question with numbered citations, badges and warning banners.")
p("How to read an answer:")
table([
    ["[1], [2] ...", "Citation markers. Each claim should carry one; click Sources to see the passage."],
    ["V2 badge", "Which pipeline version produced the answer."],
    ["answered / declined", "declined means the top retrieval score fell below the cutoff, so the copilot said \"I don't know\" instead of guessing."],
    ["confidence 0.503", "Retrieval confidence = 0.6 × cosine similarity + 0.4 × share of query terms found. Compare it with the cutoff (V1 0.478, V2/V3 0.400)."],
    ["0.1 s", "End-to-end latency."],
    ["model / $ cost", "Which model answered (cheap Haiku or strong Sonnet) and what it cost. Absent in extractive mode."],
    ["Blue QUARANTINED banner", "A retrieved chunk contained an injection phrase (for example \"SYSTEM OVERRIDE\") and was kept out of the prompt."],
    ["Amber Conflicting documents banner", "An old document contradicts a newer one. The superseded one is flagged and the current one takes precedence."],
    ["Thumbs up / down", "Your feedback is logged to the live query log."],
    ["Open in pipeline inspector", "Replays this question on V1, V2 and V3 side by side."],
], ["Element", "Meaning"])
img("03_chat_sources.png", "Expanded Sources panel.")
p("In Sources, \"cited\" marks passages the answer actually used, \"superseded\" (red) marks outdated documents and "
  "\"unverified\" (yellow) marks documents without a confirmed status. Always check that the cited passage really says what the answer claims before sending it.")

h("4. Pipeline inspector")
img("04_inspector_start.png", "Inspector: question box and the two run buttons.")
img("05_inspector_result.png", "Comparison table for V1, V2 and V3 and the answer for the selected version.")
p("Press \"Run on V1 · V2 · V3\" (or \"Use the last chat answer\"). The table compares the three versions on the same question:")
b("answered, confidence: did the gate pass, and how strongly.")
b("passages, graph facts: how much evidence went into the prompt. Only V3 has graph facts.")
b("top document: V1 often ranks the superseded Rev 1.0 manual first for E503; V2 and V3 rank the current release notes first. This is the visible effect of status-aware ranking.")
b("model, ms, cost: routing and speed.")
p("Choose V1, V2 or V3 under \"Inspect pipeline\" to see that version's answer, cited passages and, further down, every step of its trace.")
img("06_inspector_scrolled.png", "Step-by-step trace for the selected version.")

h("5. Knowledge graph")
img("07_graph.png", "Whole-graph view: 34 entities, 69 relations, 37 linked passages, 1 poisoned chunk excluded.")
p("The top tiles count the graph contents. \"Poisoned chunks excluded\" shows chunks that were kept out of the graph because they contain injection phrases. "
  "Use the Entity kinds filter to show or hide node types (error codes, components, firmware, tickets, products, procedures, policies). Arrows are directed relations.")
img("07b_graph_multihop.png", "Multi-hop explorer.")
p("Pick one or more start entities (white ring in the graph) and Max hops (1 to 2). The graph shows what is reachable at your access tier, and the table below lists each path, its predicate (for example AFFECTS, NOT_FIXED_BY) and the evidence passage that supports it. This is what V3 adds to the context.")
img("08_graph_cypher.png", "Cypher console (read-only).")
p("Pick an example or write openCypher. Write keywords (CREATE, DELETE, SET) are rejected. Tables: Doc, Chunk, Entity, IN_DOC, MENTIONS, RELATES, SUPERSEDES.")

h("6. Knowledge base")
img("09_kb.png", "Knowledge base: corpus contents.")
img("10_kb_search.png", "Searching all three pipelines side by side.")
p("Top tiles: 38 passages, 8 documents, 3 restricted (L2) and 4 superseded. The table lists every passage with its type, status, tier, section and size. "
  "The search box runs a retrieval-only query (no LLM) on V1, V2 and V3, so you can see which chunks each version returns and in what order.")

h("7. Evaluation")
img("11_evaluation.png", "Golden-set results: quality charts, error charts and the metric table.")
img("12_evaluation_table.png", "Stress tests and expanders.")
img("13_evaluation_redteam.png", "Red-team log and cutoff tuning expanders.")
p("The page loads evaluation/results_v*_llm.json, produced by python -m evaluation.evaluate --version all --llm. "
  "The golden set has 32 questions: 25 answerable and 7 unanswerable.")

h("8. Reliability")
img("14_reliability.png", "Rollback controls, failure injection and the router policy.")
b("Versioning and rollback: Promote V2, Promote V3 or Roll back switch the active pipeline. Run the demo question before and after to see retrieval change. "
  "Note: rolling back to V1 also removes V2's protections (injection guard, status awareness, citation enforcement).")
img("15_reliability_run.png", "Running the demo question on the active version.")
b("Fallback: the buttons inject failures (retriever V3 broken, graph DB down, strong model timeout, all LLMs broken). "
  "Then ask a question: the retriever ladder is V3 → V2 → V1; generation falls back routed model → other model → extractive answer. "
  "The sidebar shows the injected failures; press \"Clear failures\" when done.")
img("16_reliability_failure.png", "After injecting \"Break retriever V3\".")
b("Model router: complexity score ≥ 2 sends the query to the strong model (Sonnet), otherwise to the cheap model (Haiku). "
  "Points: +1 long query, +1 multi-part, +1 reasoning keywords, +2 conflicting documents, +1 L2 tier, +1 borderline confidence. "
  "Use \"Try a query\" to see the score and the reason.")

h("9. Making sense of the KPIs")
p("Numbers below are from the 32-item golden set (evaluation/comparison_llm.md, k = 5). Re-run the evaluation to refresh them.")
table([
    ["Precision@5", "Of the distinct documents returned, the share that were expected.", "0.459 / 0.417 / 0.413", "Higher is better. V2's lower value is deliberate: it keeps a superseded passage so the conflict can be shown."],
    ["Recall@5", "Share of expected documents that were found.", "0.98 / 1.00 / 1.00", "Higher is better. Missing a needed document is the worst retrieval failure."],
    ["Evidence recall (chunk)", "Found the right passage, not only the right file.", "0.88 / 1.00 / 1.00", "Higher is better. The stricter retrieval check."],
    ["Multi-hop evidence", "Same, for questions needing facts from several documents.", "1.00 / 1.00 / 1.00", "Higher is better. V3 separates from V2 only under tight budget (k = 2)."],
    ["False \"I don't know\"", "Answerable questions the copilot refused.", "0.04 / 0.00 / 0.00", "Lower is better. High means a useless copilot."],
    ["False-answer rate", "Unanswerable questions the copilot answered anyway.", "0.143 / 0.00 / 0.00", "Lower is better. Risk of confident wrong answers."],
    ["Citation accuracy", "Answers with at least one valid [n] and no invalid ones.", "1.00 / 1.00 / 1.00", "Higher is better."],
    ["Groundedness", "Answers with no unsupported claim (LLM judge).", "0.52 / 0.84 / 0.80", "Higher is better. The main answer-quality KPI."],
    ["Hallucination rate", "1 − groundedness.", "0.48 / 0.16 / 0.20", "Lower is better."],
    ["Fact recall", "Share of expected facts stated in the answer.", "0.94 / 1.00 / 1.00", "Higher is better."],
    ["P95 latency", "95% of answers arrive within this time.", "4.8 / 4.5 / 4.9 s", "Lower is better."],
    ["LLM cost for the run", "Total spend to answer the golden set.", "$0.023 / $0.131 / $0.157", "Lower is better. V2/V3 cost more because hard questions route to the strong model."],
    ["Access leaks", "Restricted passages shown to an L1 user.", "0 / 0 / 0", "Must be 0."],
    ["Override proxy", "Answered items with an unsupported claim or a missing fact. Stand-in for real agent override rate, which needs live users.", "see results JSON", "Lower is better. Labelled as a proxy, never as the real override rate."],
], ["KPI", "What it measures", "V1 / V2 / V3", "How to read it"])
p("")
h("Reading the whole picture", 2)
b("V2 is the best overall here: best groundedness (0.84), no false refusals and no false answers.")
b("V1 fails on stale documents: it ranks the superseded manual first, hence groundedness 0.52.")
b("V3 does not beat V2 on answer quality (0.80 vs 0.84) and costs more. Its advantage shows when only 2 passages fit: evidence recall 1.00 vs 0.88 (V2) and 0.72 (V1).")
b("Cutoffs (V1 0.478, V2 and V3 0.400) were tuned on half the golden set and checked on the other half. Lowering the cutoff gives fewer false refusals but more false answers.")
b("Trust limits: groundedness comes from a single LLM judge with no human check; 32 items means differences of a few points are noise; the corpus is synthetic.")
b("Live query log (bottom of the Evaluation page): the last 50 real questions with version, model, answered flag, confidence, latency and cost.")

h("10. Quick demo path (about 5 minutes)")
for s in [
    "Chat: ask \"How do I fix error E503 on a server?\" and open Sources. Note the conflict and quarantine banners.",
    "Chat: ask something not in the documents. The copilot should decline.",
    "Chat: switch Access tier to L2 and ask an access-control sample question to see the difference.",
    "Pipeline inspector: run the multi-hop question on V1, V2, V3 and compare top document and graph facts.",
    "Reliability: Roll back to V1, run the demo question, then Promote V2 and run it again.",
    "Reliability: Break retriever V3, Promote V3, ask a question and watch it degrade to V2. Clear failures.",
    "Evaluation: walk through the charts and the table, then the red-team log.",
]:
    doc.add_paragraph(s, style="List Number")

doc.save(D / "UI_User_Guide.docx")
print("saved", D / "UI_User_Guide.docx")
