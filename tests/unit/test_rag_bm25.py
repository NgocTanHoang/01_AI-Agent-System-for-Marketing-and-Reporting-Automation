from __future__ import annotations

import json

import pytest

from src.rag.bm25 import BM25IndexCorruptionError, BM25OkapiIndex, DualTokenizer


def _sample_docs():
    return [
        {
            "chunk_id": "doc_vi_1",
            "text": "Chiến lược marketing và định vị thương hiệu smartphone cao cấp tại Việt Nam.",
            "metadata": {"source_id": "s1", "domain": "marketing_strategy_planning", "verification_status": "verified"},
        },
        {
            "chunk_id": "doc_en_2",
            "text": "Average Selling Price (ASP) and ROAS proxy optimization for TikTok campaigns.",
            "metadata": {"source_id": "s2", "domain": "advertising_promotion", "verification_status": "verified"},
        },
        {
            "chunk_id": "doc_mix_3",
            "text": "Playbook TikTok creator cho chiến dịch Galaxy S26 tập trung AI camera và trade-in.",
            "metadata": {"source_id": "s3", "domain": "content_marketing", "verification_status": "pending_review"},
        },
    ]


def test_bm25_empty_corpus_empty_query_and_ranking():
    idx = BM25OkapiIndex()
    assert idx.search("marketing") == []

    idx.build(_sample_docs())
    assert idx.count() == 3
    assert idx.search("") == []
    assert idx.search("   ") == []

    hits = idx.search("TikTok Galaxy S26 AI camera", top_k=3)
    assert hits and hits[0].chunk_id == "doc_mix_3"
    assert hits[0].bm25_rank == 1 and hits[0].bm25_score > 0


@pytest.mark.parametrize(
    "query,expected_id",
    [
        ("chiến lược marketing", "doc_vi_1"),
        ("chien luoc marketing", "doc_vi_1"),
        ("thương hiệu", "doc_vi_1"),
        ("thuong hieu", "doc_vi_1"),
        ("định vị", "doc_vi_1"),
        ("dinh vi", "doc_vi_1"),
        ("Average Selling Price ROAS", "doc_en_2"),
        ("chiến dịch Galaxy S26 creator", "doc_mix_3"),
    ],
)
def test_bm25_vietnamese_diacritics_english_and_mixed_queries(query, expected_id):
    idx = BM25OkapiIndex().build(_sample_docs())
    hits = idx.search(query, top_k=3)
    assert hits, f"Expected hits for '{query}'"
    assert hits[0].chunk_id == expected_id
    # Original content must remain untouched (with diacritics)
    if expected_id == "doc_vi_1":
        assert "Chiến lược marketing" in hits[0].content


def test_dual_tokenizer_does_not_double_score_exact_match():
    orig, norm = DualTokenizer.tokenize_dual("Định vị thương hiệu")
    assert orig == ["định", "vị", "thương", "hiệu"]
    assert norm == ["dinh", "vi", "thuong", "hieu"]

    idx = BM25OkapiIndex().build(_sample_docs())
    exact_hits = idx.search("định vị", top_k=1)
    norm_hits = idx.search("dinh vi", top_k=1)
    assert exact_hits[0].bm25_score >= norm_hits[0].bm25_score


def test_bm25_metadata_filter_add_remove_duplicates_and_determinism():
    idx = BM25OkapiIndex().build(_sample_docs())
    # Duplicate doc_id overwrites deterministically without inflating count
    idx.add_documents([_sample_docs()[0]])
    assert idx.count() == 3

    filtered = idx.search("marketing", top_k=5, filters={"domain": "advertising_promotion"})
    assert filtered == []

    idx.add_documents([{"chunk_id": "doc_4", "text": "Marketing budget allocation rule.", "metadata": {"domain": "advertising_promotion"}}])
    assert idx.count() == 4
    hits_filtered = idx.search("marketing", top_k=5, filters={"domain": "advertising_promotion"})
    assert [h.chunk_id for h in hits_filtered] == ["doc_4"]

    idx.remove_documents(["doc_4"])
    assert idx.count() == 3
    assert idx.search("allocation") == []

    run1 = [h.chunk_id for h in idx.search("TikTok", top_k=3)]
    run2 = [h.chunk_id for h in idx.search("TikTok", top_k=3)]
    assert run1 == run2


def test_bm25_atomic_persistence_and_corruption_detection(tmp_path):
    index_path = tmp_path / "bm25_index_v2.json"
    idx = BM25OkapiIndex().build(_sample_docs())
    idx.save(index_path)

    payload = json.loads(index_path.read_text(encoding="utf-8"))
    for key in (
        "schema_version",
        "index_version",
        "created_at",
        "updated_at",
        "tokenizer_version",
        "corpus_fingerprint",
        "document_count",
        "document_ids",
        "document_lengths",
        "average_document_length",
        "term_frequencies",
        "document_frequencies",
        "idf_values",
    ):
        assert key in payload

    loaded = BM25OkapiIndex.load(index_path)
    assert loaded.count() == 3
    assert loaded.corpus_fingerprint == idx.corpus_fingerprint
    assert loaded.search("định vị")[0].chunk_id == "doc_vi_1"

    # Tampering triggers BM25IndexCorruptionError
    tampered = dict(payload)
    tampered["corpus_fingerprint"] = "deadbeef"
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(BM25IndexCorruptionError, match="fingerprint"):
        BM25OkapiIndex.load(tampered_path)

    bad_json = tmp_path / "corrupt.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    with pytest.raises(BM25IndexCorruptionError):
        BM25OkapiIndex.load(bad_json)
