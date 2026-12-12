# V1 vs V2 (retrieval + gate only)

| Metric | V1 | V2 | V3 |
|---|---|---|---|
| k | 2 | 2 | 2 |
| llm | False | False | False |
| items | 32 | 32 | 32 |
| cutoff | 0.478 | 0.4 | 0.4 |
| precision_at_k | 0.68 | 0.613 | 0.577 |
| recall_at_k | 0.76 | 0.94 | 0.98 |
| hit_rate | 0.84 | 1 | 1 |
| evidence_recall_chunk_level | 0.72 | 0.88 | 1 |
| evidence_recall_multihop | 0.6 | 0.8 | 1 |
| false_idk_rate | 0.04 | 0.04 | 0.04 |
| false_answer_rate | 0.143 | 0.0 | 0.0 |
| access_leaks | 0 | 0 | 0 |
| latency_mean_ms | 21.7 | 20.6 | 27.7 |
| latency_p95_ms | 27.9 | 24.4 | 35.4 |
| cost_usd | 0.0 | 0.0 | 0.0 |
