from __future__ import annotations

from src.core.knowledge.taxonomy import KnowledgeOriginCategory, KnowledgeSourceTier, ReliabilityLevel
from src.rag.citations import (
    CitationBuilder,
    CitationRecord,
    CitationValidator,
    ClaimRecord,
    GroundedAnswer,
    compute_chunk_content_hash,
)
from src.rag.schemas import RetrievalHit


def _make_hit(
    *,
    chunk_id: str = "c1",
    source_id: str = "src_1",
    content: str = "TikTok Galaxy S26 campaign focuses on AI camera and trade-in.",
    version: str = "1.0.0",
    verification_status: str = "verified",
    source_tier: str = KnowledgeSourceTier.INTERNAL_PROJECT_DATA.value,
) -> RetrievalHit:
    return RetrievalHit(
        document_id=chunk_id,
        knowledge_id="k1",
        source_id=source_id,
        chunk_id=chunk_id,
        knowledge_type="BEST_PRACTICE",
        domain="advertising_promotion",
        category="playbook",
        content=content,
        metadata={
            "source": "Di Dong Viet Playbook",
            "version": version,
            "verification_status": verification_status,
            "source_tier": source_tier,
            "origin_category": KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET.value,
            "reliability_level": ReliabilityLevel.INTERNAL_OPERATIONAL.value,
            "section_path": "TikTok > Camera",
        },
        rrf_score=0.016,
        final_rank=1,
        retrieval_method="hybrid",
        verification_status=verification_status,
        reliability_level=ReliabilityLevel.INTERNAL_OPERATIONAL.value,
    )


def test_citation_builder_preserves_provenance_and_never_fabricates_page_or_uri():
    hit = _make_hit()
    citations = CitationBuilder.from_retrieval_hits([hit])
    assert len(citations) == 1
    cit = citations[0]
    assert cit.source_id == "src_1"
    assert cit.chunk_id == "c1"
    assert cit.content_hash == compute_chunk_content_hash(hit.content)
    assert cit.source_version == "1.0.0"
    assert cit.page_number is None
    assert cit.source_uri is None
    assert cit.evidence_origin == "internal_data"


def test_citation_validator_detects_missing_hash_version_unverified_and_llm_generated():
    h_valid = _make_hit(chunk_id="c_ok", source_id="src_1")
    h_valid_2 = _make_hit(chunk_id="c_ok_2", source_id="src_1", content="Trade-in offers boost Galaxy S26 conversion.")
    h_missing = _make_hit(chunk_id="c_missing", source_id="src_2")
    h_bad_hash = _make_hit(chunk_id="c_hash", source_id="src_1")
    h_bad_ver = _make_hit(chunk_id="c_ver", source_id="src_1", version="2.0.0")
    h_unv = _make_hit(chunk_id="c_unv", source_id="src_3", verification_status="unverified")
    h_llm = _make_hit(chunk_id="c_llm", source_id="src_4", source_tier=KnowledgeSourceTier.LLM_GENERATED.value)

    citations = CitationBuilder.from_retrieval_hits([h_valid, h_valid_2, h_missing, h_bad_hash, h_bad_ver, h_unv, h_llm])
    chunk_store = {
        "c_ok": {"source_id": "src_1", "text": h_valid.content, "version": "1.0.0", "verification_status": "verified"},
        "c_ok_2": {"source_id": "src_1", "text": h_valid_2.content, "version": "1.0.0", "verification_status": "verified"},
        "c_hash": {"source_id": "src_1", "text": "TAMPERED TEXT", "version": "1.0.0", "verification_status": "verified"},
        "c_ver": {"source_id": "src_1", "text": h_bad_ver.content, "version": "1.0.0", "verification_status": "verified"},
        "c_unv": {"source_id": "src_3", "text": h_unv.content, "version": "1.0.0", "verification_status": "unverified"},
        "c_llm": {
            "source_id": "src_4",
            "text": h_llm.content,
            "version": "1.0.0",
            "verification_status": "pending_review",
            "source_tier": KnowledgeSourceTier.LLM_GENERATED.value,
        },
    }

    claims = [
        ClaimRecord(claim_id="cl1", text="Galaxy S26 TikTok campaign focuses on AI camera.", citation_ids=[citations[0].citation_id]),
        ClaimRecord(claim_id="cl2", text="Unrelated weather forecast in Hanoi tomorrow.", citation_ids=[citations[0].citation_id]),
        ClaimRecord(claim_id="cl3", text="Claim with zero citations.", citation_ids=[]),
    ]

    summary = CitationValidator().validate(citations=citations, chunk_store=chunk_store, claims=claims)
    assert [c.chunk_id for c in summary.valid_citations] == ["c_ok", "c_ok_2"]
    # Two chunks from same source_id="src_1" count as 1 independent source
    assert summary.independent_source_count == 1

    invalid_reasons = {rec.chunk_id: rec.reason_codes for rec in summary.invalid_citations}
    assert "CHUNK_NOT_FOUND" in invalid_reasons["c_missing"]
    assert "CONTENT_HASH_MISMATCH" in invalid_reasons["c_hash"]
    assert "VERSION_MISMATCH" in invalid_reasons["c_ver"]
    assert "UNVERIFIED_SOURCE" in invalid_reasons["c_unv"]
    assert "LLM_GENERATED_QUARANTINED" in invalid_reasons["c_llm"]

    assert summary.claims[0].supported is True
    assert summary.claims[1].supported is False  # Decorative citation rejected
    assert summary.claims[2].supported is False
    assert len(summary.unsupported_claims) == 2

    grounded = GroundedAnswer(
        answer="Grounded summary.",
        claims=summary.claims,
        citations=summary.valid_citations,
        invalid_citations=summary.invalid_citations,
        unsupported_claims=summary.unsupported_claims,
    )
    assert len(grounded.citations) == 2 and len(grounded.invalid_citations) == 5


def test_def06_negation_contradictions_mismatches_and_structural_rejection():
    h_student = _make_hit(chunk_id="c_stu", source_id="src_1", content="The student is focused.")
    h_s26 = _make_hit(chunk_id="c_s26", source_id="src_1", content="In Q1 2025 TikTok Galaxy S26 campaign focuses on AI camera with 20% budget.")
    cits = CitationBuilder.from_retrieval_hits([h_student, h_s26])

    # Structural rejection: unknown source_id and empty retrieval_method
    cit_unknown = cits[0].model_copy(update={"citation_id": "cit_unk", "source_id": "unknown"})
    cit_no_method = cits[0].model_copy(update={"citation_id": "cit_nom", "retrieval_method": ""})

    chunk_store = {
        "c_stu": {"source_id": "src_1", "text": h_student.content, "version": "1.0.0", "verification_status": "verified"},
        "c_s26": {"source_id": "src_1", "text": h_s26.content, "version": "1.0.0", "verification_status": "verified"},
    }

    claims = [
        ClaimRecord(claim_id="neg_1", text="The student is not focused.", citation_ids=[cits[0].citation_id]),
        ClaimRecord(claim_id="neg_2", text="TikTok Galaxy S26 campaign does NOT focus on AI camera.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="num_bad", text="In Q1 2025 TikTok Galaxy S26 campaign uses 35% budget.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="ent_bad", text="In Q1 2025 Facebook iPhone 17 campaign focuses on AI camera.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="time_bad", text="In Q1 2026 TikTok Galaxy S26 campaign focuses on AI camera with 20% budget.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="ok_1", text="In Q1 2025 TikTok Galaxy S26 campaign focuses on AI camera with 20% budget.", citation_ids=[cits[1].citation_id]),
    ]

    summary = CitationValidator().validate(
        citations=[*cits, cit_unknown, cit_no_method],
        chunk_store=chunk_store,
        claims=claims,
    )

    invalid_map = {rec.citation_id: rec.reason_codes for rec in summary.invalid_citations}
    assert "INVALID_SOURCE_ID" in invalid_map["cit_unk"]
    assert "MISSING_RETRIEVAL_METHOD" in invalid_map["cit_nom"]

    by_id = {c.claim_id: c for c in summary.claims}
    assert by_id["neg_1"].supported is False
    assert by_id["neg_1"].grounding_status == "contradicted"
    assert by_id["neg_2"].supported is False
    assert by_id["neg_2"].grounding_status == "contradicted"
    assert by_id["num_bad"].supported is False
    assert by_id["ent_bad"].supported is False
    assert by_id["time_bad"].supported is False
    assert by_id["ok_1"].supported is True
    assert by_id["ok_1"].grounding_status == "supported"


def test_aud2_04_temporal_claim_grounding_cases():
    h_undated = _make_hit(chunk_id="c_undated", source_id="src_1", content="Revenue increased by 20%.")
    h_q1_2025 = _make_hit(chunk_id="c_q1_25", source_id="src_1", content="In Q1 2025, revenue increased by 20%.")
    h_q1_2026 = _make_hit(chunk_id="c_q1_26", source_id="src_1", content="In Q1 2026, revenue increased by 20%.")
    h_multi = _make_hit(chunk_id="c_multi", source_id="src_1", content="In Q1 2025 sales rose 10% and in Q1 2026 revenue increased by 20%.")

    cits = CitationBuilder.from_retrieval_hits([h_undated, h_q1_2025, h_q1_2026, h_multi])
    # Document creation timestamp (2026-12-03) must NOT satisfy undated event claim
    chunk_store = {
        "c_undated": {"source_id": "src_1", "text": h_undated.content, "version": "1.0.0", "verification_status": "verified", "created_at": "2026-12-03T00:00:00+00:00"},
        "c_q1_25": {"source_id": "src_1", "text": h_q1_2025.content, "version": "1.0.0", "verification_status": "verified"},
        "c_q1_26": {"source_id": "src_1", "text": h_q1_2026.content, "version": "1.0.0", "verification_status": "verified"},
        "c_multi": {"source_id": "src_1", "text": h_multi.content, "version": "1.0.0", "verification_status": "verified"},
    }

    claims = [
        ClaimRecord(claim_id="t_missing", text="In Q1 2026, revenue increased by 20%.", citation_ids=[cits[0].citation_id]),
        ClaimRecord(claim_id="t_year_doc", text="In 2026, revenue increased by 20%.", citation_ids=[cits[0].citation_id]),
        ClaimRecord(claim_id="t_rel_missing", text="Last quarter revenue increased by 20%.", citation_ids=[cits[0].citation_id]),
        ClaimRecord(claim_id="t_undated_ok", text="Revenue increased by 20%.", citation_ids=[cits[0].citation_id]),
        ClaimRecord(claim_id="t_contradict_q", text="In Q1 2026, revenue increased by 20%.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="t_contradict_y", text="In 2026, revenue increased by 20%.", citation_ids=[cits[1].citation_id]),
        ClaimRecord(claim_id="t_exact_ok", text="In Q1 2026, revenue increased by 20%.", citation_ids=[cits[2].citation_id]),
        ClaimRecord(claim_id="t_multi_ok", text="In Q1 2026, revenue increased by 20%.", citation_ids=[cits[3].citation_id]),
    ]

    summary = CitationValidator().validate(citations=cits, chunk_store=chunk_store, claims=claims)
    by_id = {c.claim_id: c for c in summary.claims}

    assert by_id["t_missing"].supported is False
    assert by_id["t_missing"].grounding_status == "unverified"
    assert by_id["t_missing"].temporal_grounding_status == "missing_temporal_evidence"

    assert by_id["t_year_doc"].supported is False
    assert by_id["t_year_doc"].temporal_grounding_status == "missing_temporal_evidence"

    assert by_id["t_rel_missing"].supported is False
    assert by_id["t_rel_missing"].temporal_grounding_status == "missing_temporal_evidence"

    assert by_id["t_undated_ok"].supported is True
    assert by_id["t_undated_ok"].temporal_grounding_status == "not_applicable"

    assert by_id["t_contradict_q"].supported is False
    assert by_id["t_contradict_q"].grounding_status == "contradicted"
    assert by_id["t_contradict_q"].temporal_grounding_status == "temporal_contradiction"

    assert by_id["t_contradict_y"].supported is False
    assert by_id["t_contradict_y"].temporal_grounding_status == "temporal_contradiction"

    assert by_id["t_exact_ok"].supported is True
    assert by_id["t_exact_ok"].temporal_grounding_status == "supported"

    assert by_id["t_multi_ok"].supported is True
    assert by_id["t_multi_ok"].temporal_grounding_status == "supported"
