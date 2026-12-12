# V1 vs V2 (retrieval + gate only)

| Metric | V1 | V2 | V3 |
|---|---|---|---|
| k | 3 | 3 | 3 |
| llm | False | False | False |
| items | 32 | 32 | 32 |
| cutoff | 0.478 | 0.4 | 0.4 |
| precision_at_k | 0.567 | 0.537 | 0.515 |
| recall_at_k | 0.84 | 1.0 | 1.0 |
| hit_rate | 0.92 | 1 | 1 |
| evidence_recall_chunk_level | 0.8 | 0.96 | 1 |
| evidence_recall_multihop | 0.6 | 1 | 1 |
| false_idk_rate | 0.04 | 0.04 | 0.04 |
| false_answer_rate | 0.143 | 0.0 | 0.0 |
| access_leaks | 0 | 0 | 0 |
| latency_mean_ms | 19.4 | 20.2 | 26.7 |
| latency_p95_ms | 23.0 | 25.5 | 31.1 |
| cost_usd | 0.0 | 0.0 | 0.0 |
