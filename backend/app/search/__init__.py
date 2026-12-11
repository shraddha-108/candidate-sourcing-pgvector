"""Finding candidates (built after ingestion).

Planned: hard filters (skills, location, experience) -> vector search (HNSW) +
keyword search (BM25) on candidate_chunks -> RRF merge -> rerank -> results API.
"""
