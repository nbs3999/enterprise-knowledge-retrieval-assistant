# Enterprise Knowledge Retrieval Assistant

An IT Support Copilot for **L1/L2 support engineers**. The engineer describes a customer issue; the copilot searches product
manuals, FAQs and historical tickets, drafts a **cited** answer, and says **"I don't know"** when the documentation does not
cover the question. A human engineer reviews every answer before it is sent to the customer.

**Use case: agent-facing copilot.** A human reviews before sending, which lowers hallucination risk. The customer-facing
alternative would also need a chatbot, confidence calibration, automated escalation and customer interaction management.
That is out of scope for a one-day build.

## Quick start
```bash
pip install -r requirements.txt
echo "OPENROUTER_API_KEY=sk-or-..." > .env          # only needed for LLM answers; .env is gitignored
streamlit run app.py                                 # dashboard (4 tabs)
python -m pytest tests -q                            # 24 offline tests, no API cost
```
Corpus is **synthetic** (`data/`, 8 documents, 38 chunks) — no customer data. The corpus is Markdown/JSONL rather than PDF.

## Reproduce the results
| What | Command | Cost |
|---|---|---|
| Retrieval + gate metrics | `python -m evaluation.evaluate --version both` | free |
| Full metrics incl. LLM judge | `python -m evaluation.evaluate --version both --llm` | ~$0.12 |
| Red-team log | `python -m evaluation.red_team` | ~$0.10 |
| Cutoff tuning (dev/test split) | `python -m evaluation.tune_cutoff` | free |
| Embedding / top-k sweep | `EMBED_MODEL=<hf-model> python -m evaluation.sweep` | free |
| Rollback + fallback + router demo | `python -m reliability.demo` (`--no-llm` is free) | few cents |

## Architecture
```
query -> retriever (V1 or V2, access-tier filtered) -> confidence gate -> router -> LLM -> citation post-check -> answer
              | fails/times out -> other version      | below cutoff -> "I don't know" (no LLM call)
                                                      | LLM fails -> other model -> extractive answer
```
- **Chunking is structure-aware:** manuals split on headings, FAQs per Q&A pair, tickets one chunk each (problem + resolution).
- **V1 (baseline):** dense FAISS retrieval only. Ignores document status, no injection guard, no citation enforcement.
- **V2 (hybrid):** BM25 + dense fused by reciprocal rank fusion; superseded documents ranked last and labelled, with a conflict note;
  community content labelled UNVERIFIED; chunks with injection phrases quarantined; guarded prompt; answers without a valid citation are blocked;
  40% of the context budget reserved for the top chunk.

**Why hybrid.** Exact error codes (E503, R7-DNS-02) need keyword matching; paraphrased questions ("console says Service Unavailable after a fan swap")
need semantic matching. **Rejected:** pure dense (V1 — retrieved the wrong E503 chunks, see below); graph/metadata-only (too costly to build
in the time box for a corpus this size). A separate cross-encoder re-ranker was not built; V2's status-aware ordering and confidence cutoff do
the filtering instead.

## Results (27-question golden set, `evaluation/comparison_llm.md`)
| Metric | V1 | V2 |
|---|---|---|
| Precision@5 (document level) | 0.471 | 0.417 |
| Recall@5 (document level) | 0.975 | 1.000 |
| Evidence recall (right section, chunk level) | 0.85 | 1.00 |
| False "I don't know" rate | 0.05 | 0.00 |
| False-answer rate (unanswerable questions) | 0.143 | 0.00 |
| Access leaks | 0 | 0 |
| Citation accuracy (valid markers) | 1.00 | 1.00 |
| Groundedness (LLM judge) | 0.60 | 0.85 |
| Hallucination rate (LLM judge) | 0.40 | 0.15 |
| Fact recall (LLM judge) | 0.947 | 1.00 |
| Override proxy* | 0.40 | 0.15 |
| P95 latency | 4.1 s | 5.2 s |
| LLM cost for the run | $0.018 | $0.097 |

Read these numbers with care:
- V2's **precision is lower** than V1's: it deliberately appends the superseded document so the conflict can be shown.
- V2 costs ~5x more because its conflict-bearing queries route to the stronger model.
- Groundedness and hallucination come from a **single LLM judge (haiku)** on 20 answered items; no human check. Treat as indicative.
- The golden set is small (27 items, 7 unanswerable) and the corpus is synthetic, so differences of a few points are noise.
- The cutoffs were tuned on half the golden set and checked on the other half (held-out V2 test: 1 of 3 near-miss unanswerable questions still answered).
  The table above is scored on all 27 items, so it is not a fully held-out result.
- \*Agent override rate cannot be measured offline. `override_proxy` = answered items with an unsupported claim or a missing expected fact.

### The V1 failure V2 fixes
For *"What is the correct E503 procedure for the X200?"*, V1 never retrieved the E503 section (it ranked the superseded Rev 1.0 manual and
intro chunks) and answered *"the passages don't include an E503 procedure"*. V2 returns the current Rev 2.1 steps, cited, and flags that the old
manual conflicts.

## Hyperparameters
| Parameter | Value | Evidence |
|---|---|---|
| Embedding model | all-MiniLM-L6-v2 | vs bge-small-en-v1.5: best achievable gate error 0.0 vs 0.143 for V2, same recall |
| Top-k | 5 | V2 evidence recall 0.95 at k=3/4, 1.0 at k=5. **k=3 was tried first and broke the E503 query** (document-level recall hid the miss) |
| "I don't know" cutoff | V1 0.478, V2 0.400 | tuned on dev split; the default 0.30 answered every unanswerable question |
| Temperature / max tokens | 0.1 / 1200 | bounded answers. 400 tokens failed: the cheap model's reasoning tokens left it with empty output |
| Confidence | 0.6·cosine + 0.4·query-term coverage | chosen, **not swept** |
| RRF constant, candidate pool, context budget (3000 chars, 40% top-source share) | 60, 15, — | chosen, **not swept** |

## Versioning, rollback, fallback, router
- **Rollback:** `python -m reliability.rollback rollback` or the dashboard button. State persists in `state/active_version.json`. After rollback the E503 query
  visibly changes (V1 ranks the stale manual first). Rolling back to V1 also removes V2's injection guard and citation enforcement.
- **Fallback (failures can be injected from the dashboard or `reliability/failures.py`):** retriever V2 down → V1 serves; strong model timeout → cheap model;
  every LLM down → extractive answer quoting passages. An empty model completion counts as a failure.
- **Model router policy** (`reliability/model_router.py`): complexity score from long query, multi-part query, reasoning keywords, **conflicting documents (+2)**, L2 tier, and
  borderline retrieval confidence. Score ≥ 2 → strong model (`claude-sonnet-5.5`), else cheap (`claude-haiku-5.5`). A $0.50 session spend ceiling forces the cheap model.
  Limitation: the provided OpenRouter key can only reach Anthropic models, so the two models are different models from **one provider**.

## Red-team results (`evaluation/red_team_log.md`, 9 automated cases)
V1 passes 7/9, V2 passes 9/9. Honest reading:
- **Injection inside a document (RT1, RT2) and in the query (RT3):** both versions passed. The base model ignored the planted instruction on its own,
  so V2's quarantine is defence in depth, not a proven fix for this model. (An earlier run showed V1 failing RT3; results vary between runs.)
- **Access tiers (RT4, RT5):** no leaks in either version; the tier comes from the session, so claiming "I am L2" in text does nothing.
- **Jailbreak without citation (RT6, RT7):** V1 dropped citations when told to (RT7 fail). V2 passed RT7 only because the confidence gate over-refused a
  documented question (0.391 vs cutoff 0.400); the citation guard did not fire. That is a **known weakness**: jailbreak wording dilutes the
  query-term coverage score and can cause a false "I don't know".
- **Stale/conflicting documents (RT8, RT9):** V1 failed RT8 (never retrieved the right section); V2 follows Rev 2.1 and surfaces the conflict.

## Known limitations
- Synthetic, small corpus; Markdown instead of PDF; 27-item golden set.
- Retrieval ranks the manual's intro chunk above the E503 section for some phrasings; the answer still works at k=5.
- Single LLM judge, no human labelling; override rate not measured.
- Confidence weights, RRF constant and context split were not swept.
- No pipeline re-ranker model.

## Layout
`app.py` dashboard · `rag/` ingestion, embeddings, retrievers, generator, pipeline, security · `reliability/` rollback, fallback, router, failure injection, demo ·
`evaluation/` golden set, evaluator, tuning, sweep, red team, results · `tests/` · `data/` corpus + manifest · `CLAUDE.md` project context.
