# V1 vs V2 (with LLM)

| Metric | V1 | V2 | V3 |
|---|---|---|---|
| k | 5 | 5 | 5 |
| llm | True | True | True |
| items | 32 | 32 | 32 |
| cutoff | 0.478 | 0.4 | 0.4 |
| precision_at_k | 0.459 | 0.417 | 0.413 |
| recall_at_k | 0.98 | 1.0 | 1.0 |
| hit_rate | 1 | 1 | 1 |
| evidence_recall_chunk_level | 0.88 | 1 | 1 |
| evidence_recall_multihop | 1 | 1 | 1 |
| false_idk_rate | 0.04 | 0.0 | 0.0 |
| false_answer_rate | 0.143 | 0.0 | 0.0 |
| access_leaks | 0 | 0 | 0 |
| latency_mean_ms | 2249.1 | 2286.4 | 2576.4 |
| latency_p95_ms | 4782.6 | 4540.7 | 4871.3 |
| cost_usd | 0.0229 | 0.1314 | 0.1567 |
| citation_accuracy | 1 | 1 | 1 |
| groundedness | 0.52 | 0.84 | 0.8 |
| hallucination_rate | 0.48 | 0.16 | 0.2 |
| fact_recall | 0.938 | 1.0 | 1.0 |
| override_proxy | 0.48 | 0.16 | 0.2 |
| llm_answers_judged | 25 | 25 | 25 |
