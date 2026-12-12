# Offline RAG evaluation

[Runner](../src/rag/evaluation.py) · [Dataset](../benchmarks/rag/dataset.json) · [Reproduction commands](DEVELOPER_AND_DEPLOYMENT_GUIDE.md#test-and-reproduce-the-benchmark)

Track A uses a 20-query corpus subset. Track B measures service-level retrieval for 56 answerable questions and abstention across all 74. The 18 unanswerable cases are the denominator for the unsafe answer rate. Times reflect one local run alongside tests, without live model calls.

- **Generated At:** `2026-12-12T09:16:25+00:00`
- **Dataset Version:** `1.0.0` (`74` items)
- **Embedding Backend:** `hash` (`offline_only=True`)
- **Isolation:** `temporary directory`

## 1. Index Build Time, Size & Memory Footprint (`tracemalloc`)

| Metric | Value |
|---|---|
| Published Sources / Indexed Chunks | 15 sources / 42 chunks |
| Lifecycle Ingest Time | 19765.40 ms |
| Dense Chroma Index Time | 363.75 ms |
| BM25 Build + Save Time | 281.74 ms |
| Total Build Time | 20410.88 ms |
| ChromaDB Size | 971.01 KB (994313 B) |
| BM25 JSON Size | 182.85 KB (187237 B) |
| Lifecycle SQLite Size | 148.00 KB (151552 B) |
| Build Peak Memory (`tracemalloc`) | 8623.84 KB |
| Query Peak Memory (`tracemalloc`) | 413.88 KB |

## 2. Track A — Pure Corpus Retrieval (`HybridKnowledgeRetriever`)

| Mode | Queries | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | P50 (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| `dense` | 20 | 0.3667 | 0.2300 | 0.8000 | 0.8500 | 0.8625 | 0.7950 | 54.74 | 64.53 |
| `bm25` | 20 | 0.4000 | 0.2400 | 0.9000 | 0.9000 | 1.0000 | 0.9320 | 3.10 | 5.51 |
| `hybrid` | 20 | 0.3833 | 0.2300 | 0.8500 | 0.8500 | 0.9500 | 0.8533 | 92.25 | 185.96 |

## 3. Track B — End-to-End Routed & Grounded Service (`KnowledgeRAGService`)

| Mode | Ans. Q | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | KT Acc (1st/Any) | Domain Acc | P50 (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `dense` | 56 | 0.3690 | 0.2250 | 0.9137 | 0.9315 | 0.9509 | 0.8910 | 0.7838 / 0.8784 | 0.3649 | 11.92 | 127.07 |
| `bm25` | 56 | 0.3690 | 0.2250 | 0.9137 | 0.9315 | 0.9688 | 0.9115 | 0.7838 / 0.8784 | 0.3649 | 11.53 | 76.46 |
| `hybrid` | 56 | 0.3690 | 0.2250 | 0.9137 | 0.9315 | 0.9688 | 0.9042 | 0.7838 / 0.8784 | 0.3649 | 14.53 | 217.91 |

## 4. Grounding & Abstention Metrics (Track B)

| Mode | Citation Acc | Source Align | Evid. Grounding | Unsup. Claim Rate | Probe Acc | Abst. Prec | Abst. Rec | Abst. F1 | False Abst. | Unsafe Ans. |
|---|---|---|---|---|---|---|---|---|---|---|
| `dense` | 1.0000 | 0.9136 | 1.0000 | 0.0000 | 0.6364 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 |
| `bm25` | 1.0000 | 0.8736 | 1.0000 | 0.0000 | 0.6364 | 0.9000 | 1.0000 | 0.9474 | 0.0357 | 0.0000 |
| `hybrid` | 1.0000 | 0.8810 | 1.0000 | 0.0000 | 0.6364 | 0.9000 | 1.0000 | 0.9474 | 0.0357 | 0.0000 |
