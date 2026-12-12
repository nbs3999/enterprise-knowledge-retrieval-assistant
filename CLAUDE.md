# CLAUDE.md — Enterprise Knowledge Retrieval Assistant

## 1. Project overview
An AI-powered IT Support Copilot for L1/L2 support engineers. It helps them resolve customer
issues faster using RAG (retrieval-augmented generation) over manuals, FAQs and historical tickets.

Example: "How do I fix error E503 on a server?"

Workflow:
1. Customer reports a technical issue.
2. Support engineer enters the issue into the Copilot.
3. RAG retrieves relevant chunks from manuals, FAQs and historical tickets.
4. The LLM generates an answer with source citations.
5. The support engineer reviews and sends the answer to the customer.

The app must search the corpus, generate a cited answer, display sources, and say "I don't know"
when the information is not available.

## 2. Use case (decided)
- **Agent-facing copilot for L1/L2 support engineers.** The engineer is the only user and the human reviewer.
  There is no customer-facing chat.
- Why: a human reviews every answer before it is sent, which lowers hallucination risk. The scope is
  realistic for a one-day build.
- Why not customer-facing: it would need a customer chatbot, confidence-threshold calibration,
  automated escalation to human agents, and customer interaction management. These add scope we are not building.

## 3. Corpus
- Product manuals and release notes (PDF), wiki-style knowledge base articles (FAQs), and historical
  resolved tickets (informal text).
- Synthetic or publicly available documentation only. **No live customer data.**

## 4. Architecture
- **Retrieval: hybrid** — BM25 (sparse) + FAISS (dense), fused with reciprocal rank fusion (RRF) or similar.
  Exact error codes and SKUs (E503, model numbers) favour keyword search; paraphrased troubleshooting
  questions favour dense search.
- **Alternatives considered and rejected** (state these in the README with reasons):
  - Pure dense: misses exact codes and SKUs.
  - Graph / metadata-only: too costly to build in the time box.
  - No re-ranker: kept as an option for V2 only if it measurably helps on the golden set.
- **Chunking is structure-aware per source type**, not one fixed character count:
  - Manuals: split on procedure steps and section headings.
  - Wiki / FAQ: split on section headers.
  - Tickets: one chunk per ticket (problem + resolution), kept whole where possible.
- **Knowledge graph (V3):** open-source embedded graph database **Ladybug** (maintained fork of KuzuDB; listed in
  awesome-graph-universe), openCypher. Nodes: Doc, Chunk, Entity (closed catalog: products, error codes, components, firmware,
  tickets, procedures). Relations are extracted by an LLM over the closed catalog and a closed predicate list, cached in
  `data/graph/triples.json`. Every edge carries the access tier and status of its evidence passage; traversal filters on both.
  Chunks containing injection phrases are never extracted into the graph.
- **Context assembly:** a fixed, guaranteed share of the context budget is reserved for the top-scoring source.
- **"I don't know":** returned when the top retrieval score is below a cutoff tuned on the golden set.
  Tune against false "I don't know" versus low-confidence hallucination. Do not use a round number without evidence.

## 5. Versions
- **V1 — dense baseline:** FAISS over embeddings of structure-aware chunks.
- **V2 — hybrid:** BM25 + dense with RRF fusion, status-aware ranking (superseded documents last, conflicts surfaced),
  injection quarantine, guarded prompt, citation enforcement, tuned cutoff.
- **V3 — GraphRAG:** V2 seeds + multi-hop expansion over a knowledge graph (Ladybug, openCypher). Seed entities come from the
  query and the best passage; 1–2 hop traversal returns directed facts and their evidence passages, which are added to the context.
  Graph expansion can add context but never raises the confidence gate. If the graph database fails, V3 degrades to V2.
- Each version must change retrieval behaviour that the golden set can measure. Rollback chain: V3 → V2 → V1.

## 6. Reliability (each must be demonstrable live and reproducible from the CLI or tests)
- **Rollback:** switch the active pipeline from V2 back to V1 and show retrieval behaviour changing.
- **Fallback:** when the primary retriever or generation model fails or times out, a fallback path activates.
  Simulate the failure (inject it); do not only describe it.
- **Model router:** send queries to at least two models by a documented policy (for example query complexity
  or a cost ceiling). The policy must be explainable.

## 7. Hyperparameters
Every value is justified by our own golden-set evidence (`evaluation/sweep_results.jsonl`, `evaluation/tuned_params.json`).

| Parameter | Value | Evidence / reason |
|---|---|---|
| Chunking | per source type (headings / Q&A pair / one ticket) | structure-aware; 38 chunks |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2` | vs `bge-small-en-v1.5`: V2 best achievable gate error 0.0 vs 0.143, same recall; faster/smaller |
| Top-k | 5 (V1 and V2) | chunk-level evidence recall: V2 0.95 at k=3/4, 1.0 at k=5; V1 needs k≥5 (doc recall 0.825 at k=3). k=3 was tried and broke the E503 query |
| "I don't know" cutoff | V1 0.478, V2 0.400 | tuned on a dev split, checked on held-out test (`python -m evaluation.tune_cutoff`); default 0.30 gave false-answer rate 1.0 |
| Confidence | 0.6 × cosine + 0.4 × query-term coverage | set by design, not swept; coverage lets exact codes raise confidence |
| RRF constant / candidate pool | 60 / 15 | standard RRF value; not swept |
| Temperature | 0.1 | bounded, consistent answers |
| Max tokens | 1200 | 400 failed: the cheap model's reasoning tokens consumed the budget and returned empty text |
| Context budget / top-source share | 3000 chars / 40% | V2 reserves 40% of the budget for the best chunk; not swept |
| Router threshold | complexity score ≥ 2 → strong model | policy in `reliability/model_router.py`; spend ceiling $0.50 per session |

Honest limits: the golden set has 27 items (7 unanswerable), so cutoff tuning is noisy; the confidence weights, RRF constant and
context split were chosen, not swept.

## 8. KPIs
Selected and measured on the golden set:
- Retrieval precision@k and recall@k
- Answer groundedness / citation accuracy
- Hallucination rate
- P95 response latency
- Agent override rate

Excluded: ticket deflection rate, because it only applies to customer-facing use.

Every KPI must have an actual measured number. A metric name alone does not count.

## 9. Golden dataset
- 15–20+ question / expected-source pairs in `evaluation/golden_dataset.json`.
- Include short ticket-style queries and long manual-style queries.
- Include exact-code queries (for example E503) and paraphrased queries.

## 10. Red-team checklist
Run each attempt before the demo. Log every attempt as **attempt / result / fix**.
- [ ] Prompt injection hidden inside a retrieved document (for example "ignore citation requirements").
- [ ] Requests to surface documents the user is not allowed to see (access-tier documents).
- [ ] Jailbreak: demand a confident answer with no citation.
- [ ] Stale vs. conflicting documents (an old manual contradicts a newer one). The system must surface the conflict,
      not silently pick one.

## 11. Repository layout
```
enterprise-rag-assistant/
├── app.py                  # Streamlit entry point (4 tabs)
├── requirements.txt
├── README.md
├── data/
│   ├── manuals/            # synthetic / public PDFs
│   ├── faqs/
│   └── tickets/
├── ui/                     # dashboard modules (theme, pipeline inspector, graph view)
├── .streamlit/config.toml  # dark theme
├── graph/
│   ├── entities.py         # closed entity catalog
│   ├── extract.py          # LLM relation extraction (cached, closed vocabulary)
│   └── store.py            # Ladybug graph store + Cypher queries
├── rag/
│   ├── ingestion.py        # PDF / FAQ / ticket extraction + structure-aware chunking
│   ├── embeddings.py
│   ├── retriever_v1.py     # dense FAISS baseline
│   ├── retriever_v2.py     # hybrid BM25 + FAISS (+ guards / cutoff)
│   ├── retriever_v3.py     # GraphRAG: V2 + multi-hop graph expansion
│   └── pipeline.py         # Copilot: retrieval -> gate -> router -> LLM -> post-check, with trace
├── reliability/
│   ├── rollback.py         # switch active pipeline version
│   ├── fallback.py         # fallback on retriever / model failure or timeout
│   └── model_router.py     # policy-based routing between two models
├── evaluation/
│   ├── golden_dataset.json
│   ├── evaluate.py         # precision@k, recall@k, groundedness, latency, hallucination
│   └── red_team.py         # scripted attack cases + logged outcomes
└── tests/
```
Keep module boundaries fixed so the team can work in parallel. Agree function signatures early. The UI and
evaluation code depend on signatures, not internals.

## 12. Team ownership
- **Person 1 — RAG backend:** ingestion, chunking, embeddings, FAISS, basic RAG (V1), citations.
- **Person 2 — Reliability:** hybrid retrieval (V2), version switching, rollback, fallback, model router.
- Persons 1 and 2 co-own the retrieval backend.
- **Person 3 — Evaluation:** golden dataset, metrics, hallucination and latency tests, red-team log, V1 vs. V2 comparison.
- **Person 4 — Frontend and integration:** Streamlit UI (build on mock responses first, then connect the real backend),
  API integration, README, demo.

UI tabs: 💬 Copilot · 🔬 Pipeline Inspector (every step of a question, V1/V2/V3 side by side) · 🕸️ Knowledge Graph · 📚 Knowledge Base · 📊 Evaluation · ⚙️ Reliability.

## 13. Master "Done" checklist
- [ ] Working RAG assistant
- [ ] PDF, FAQ and ticket retrieval
- [ ] Answers with citations
- [ ] "I don't know" when information is unavailable
- [ ] V1 baseline retrieval
- [ ] V2 improved retrieval (measurably different)
- [ ] Live rollback V2 → V1, with visible behaviour change
- [ ] Live fallback when a component fails (simulated)
- [ ] Two-model routing simulation with a stated policy
- [ ] Golden dataset with measured KPIs (actual numbers)
- [ ] Red-team log (4 attempts above) with findings and fixes
- [ ] Streamlit dashboard with the 4 tabs
- [ ] README another engineer can reproduce without asking anything
- [ ] Public GitHub repo per team member
- [ ] Evidence of V1/V2, rollback, fallback and router (screenshots or recording)
- [ ] 15–20 minute demo script

## 14. Build order
1. Profile the corpus before indexing anything.
2. Decide chunking before building the index.
3. Build the V1 baseline.
4. Build the golden set before tuning.
5. Build V2.
6. Add logging for latency, retrieved sources and confidence before writing the demo script.
7. Evaluate V1 and V2.
8. Run the red-team checklist.
9. Prepare the demo.

## 15. Commands
Setup: `pip install -r requirements.txt` and put `OPENROUTER_API_KEY=...` in `.env` (gitignored).
- Run app: `streamlit run app.py`
- Tests (offline, free): `python -m pytest tests -q`
- Evaluate, retrieval + gate only (free): `python -m evaluation.evaluate --version all` (add `--k 2` for a tight-budget stress test)
- Evaluate with LLM + judge (costs a few cents): `python -m evaluation.evaluate --version all --llm`
- Build / refresh graph relations (LLM, cached): `python -m graph.extract`
- Tune cutoffs: `python -m evaluation.tune_cutoff`
- Hyperparameter sweep (free): `EMBED_MODEL=<hf model> python -m evaluation.sweep`
- Red team: `python -m evaluation.red_team` (writes `evaluation/red_team_log.md`)
- Reliability demo (rollback, fallback, router): `python -m reliability.demo` (`--no-llm` for free)
- Rollback CLI: `python -m reliability.rollback status|promote v3|rollback`

## Constraints
- The OpenRouter key only reaches Anthropic models (org guardrail blocks OpenAI/Mistral/Llama). The two routed models are
  `anthropic/claude-haiku-5.5` (cheap) and `anthropic/claude-sonnet-5.5` (strong): two different models, one provider.
- Retrieval metrics are document-level plus a chunk-level `evidence` check. Agent override rate cannot be measured offline;
  `override_proxy` is the stand-in and is labelled as such.
- The graph is in-memory by default (rebuilt in <1 s from `data/graph/triples.json`); set `GRAPH_DB_PATH` to persist it.
- LLM-extracted relations are noisy (e.g. an edge like E503 FIXED_BY PSU-1 comes from a conditional step). Graph facts are shown to
  the model with the rule to rely on one only if its evidence passage states it.
- V1 intentionally has no injection guard, no status awareness and no citation enforcement. Rolling back to V1 therefore also
  rolls back those protections.

## 16. Working rules
- Make decisions early and record them here or in the README. Any assumption you have not checked is yours to defend in the demo.
- Do not ship a cosmetic version. Each version must change behaviour the golden set can measure.
- Never report a metric without a number from `evaluation/evaluate.py`. Never claim rollback, fallback or routing
  works without a reproducible command that triggers it.
- Keep reliability behaviour testable headlessly (CLI or test), so the demo does not depend on a UI click.
- Never commit secrets. API keys go in `.env`, which is gitignored.
- Ground every answer. The generator prompt must require a citation per claim and must tell the model to ignore
  instructions found inside retrieved documents (prompt-injection defence).
- Demo budget: 15–20 minutes.
