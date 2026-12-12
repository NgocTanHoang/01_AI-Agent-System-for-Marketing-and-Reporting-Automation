from __future__ import annotations

import app as web_app
from src.rag.abstention import AbstentionEvaluator, AbstentionStatus
from src.rag.citations import CitationRecord
from src.rag.context_budget import AGENT_KNOWLEDGE_SCOPES, ContextBudgetManager, estimate_tokens
from src.rag.schemas import RetrievalHit, RetrievalResponse, RetrievalTrace


def test_context_budget_manager_prioritizes_dedups_and_preserves_cits():
    hits = [
        RetrievalHit(
            document_id="doc1",
            knowledge_id="doc.brand",
            source_id="brand_doc",
            chunk_id="brand_doc::c1",
            knowledge_type="BEST_PRACTICE",
            domain="brand_management",
            content="Di Dong Viet focuses on trade-in support and 0% installments.",
            final_rank=1,
            retrieval_method="hybrid",
            verification_status="verified",
            is_verified_evidence=True,
        ),
        RetrievalHit(
            document_id="doc1",
            knowledge_id="doc.brand",
            source_id="brand_doc",
            chunk_id="brand_doc::c1",
            knowledge_type="BEST_PRACTICE",
            domain="brand_management",
            content="Di Dong Viet focuses on trade-in support and 0% installments.",
            final_rank=2,
            retrieval_method="hybrid",
            verification_status="verified",
            is_verified_evidence=True,
        ),
        RetrievalHit(
            document_id="formula.asp",
            knowledge_id="formula.asp",
            source_id="knowledge_registry",
            chunk_id="registry::formula.asp::v1.0.0",
            knowledge_type="FORMULA",
            domain="pricing_strategy",
            content="ASP = revenue / units_sold",
            final_rank=3,
            retrieval_method="registry_formula",
            verification_status="verified",
            is_verified_evidence=True,
        ),
    ]
    cits = [
        CitationRecord(
            citation_id="cit_brand_1",
            source_id="brand_doc",
            chunk_id="brand_doc::c1",
            content_hash="h1" * 32,
            source_title="Brand Doc",
            source_type="BEST_PRACTICE",
            verification_status="verified",
            retrieval_method="hybrid",
        ),
        CitationRecord(
            citation_id="cit_asp_1",
            source_id="knowledge_registry",
            chunk_id="registry::formula.asp::v1.0.0",
            content_hash="h2" * 32,
            source_title="ASP Formula",
            source_type="FORMULA",
            verification_status="verified",
            retrieval_method="registry_formula",
        ),
    ]
    mgr = ContextBudgetManager(max_chunks_per_source=2)
    packed = mgr.pack(hits, cits, max_tokens=1200)

    assert len(packed.included_citations) == 2  # Duplicate chunk dropped
    # Tier 1 registry formula prioritized before Tier 2 prose
    assert packed.formatted_context.index("[CIT:cit_asp_1") < packed.formatted_context.index("[CIT:cit_brand_1")
    assert "source:knowledge_registry" in packed.formatted_context
    assert packed.estimated_tokens == estimate_tokens(packed.formatted_context) or packed.estimated_tokens > 0
    assert len(AGENT_KNOWLEDGE_SCOPES) == 7


def test_entity_absent_and_temporal_relevance_gate():
    evaluator = AbstentionEvaluator()
    hit = RetrievalHit(
        document_id="sales_q1",
        knowledge_id="doc.sales_data_q1_2026",
        source_id="sales_data_q1_2026",
        chunk_id="sales_data_q1_2026::chunk_001",
        knowledge_type="CASE_STUDY",
        domain="sales_customer_lifecycle",
        content="Thang 2/2026: Galaxy S26 Ultra dat 1,500 may; doanh thu uoc tinh 45 ty VND.",
        metadata={"source": "sales_data_q1_2026.txt", "verification_status": "verified"},
        final_rank=1,
        retrieval_method="hybrid",
        verification_status="verified",
        is_verified_evidence=True,
    )
    resp = RetrievalResponse(
        query="test",
        retrieval_mode="hybrid",
        results=[hit],
        total_results=1,
        retrieval_trace=RetrievalTrace(selected_knowledge_types=["CASE_STUDY"], selected_domains=["sales_customer_lifecycle"]),
    )

    # Absent alphanumeric promo code -> blocked
    d_code = evaluator.evaluate(query="Check promo code TET2024FIX for accessories", retrieval_response=resp)
    assert d_code.can_answer is False
    assert d_code.status == AbstentionStatus.INSUFFICIENT_EVIDENCE
    assert "QUERY_ENTITY_ABSENT_IN_EVIDENCE" in d_code.reason_codes

    # Absent future year -> blocked
    d_year = evaluator.evaluate(query="Doanh thu Galaxy S28 Ultra trong quy Q4 2027", retrieval_response=resp)
    assert d_year.can_answer is False
    assert d_year.status == AbstentionStatus.INSUFFICIENT_EVIDENCE

    # Valid grounded query -> allowed
    d_ok = evaluator.evaluate(query="Doanh thu Galaxy S26 Ultra trong thang 2/2026", retrieval_response=resp)
    assert d_ok.can_answer is True
    assert d_ok.status == AbstentionStatus.SUFFICIENT_EVIDENCE


def test_sse_payload_sanitizer_strips_prompts_and_redacts_secrets():
    raw_payload = {
        "run_id": "abc123",
        "status": "RUNNING",
        "system_prompt": "SECRET_SYSTEM_PROMPT_DO_NOT_LEAK",
        "user_prompt": "SECRET_USER_PROMPT",
        "api_key": "nvapi-1234567890abcdef",
        "logs": [
            {
                "agent_name": "Data Analyst Agent",
                "message": "Using Authorization: Bearer supersecret_token_999",
                "raw_prompt": "internal template",
            }
        ],
    }
    sanitized = web_app._sanitize_sse_payload(raw_payload)
    assert "system_prompt" not in sanitized
    assert "user_prompt" not in sanitized
    assert "api_key" not in sanitized
    assert "raw_prompt" not in sanitized["logs"][0]
    assert "supersecret_token_999" not in sanitized["logs"][0]["message"]
