from __future__ import annotations

from src.rag.abstention import AbstentionEvaluator, AbstentionStatus
from src.rag.citations import CitationBuilder, CitationValidator, ClaimRecord
from src.rag.schemas import RetrievalHit, RetrievalResponse, RetrievalTrace


def _hit(
    *,
    chunk_id: str,
    source_id: str,
    content: str,
    verification_status: str = "verified",
    has_provenance: bool = True,
) -> RetrievalHit:
    meta = (
        {
            "knowledge_id": f"k_{chunk_id}",
            "source_id": source_id,
            "source": f"Source {source_id}",
            "version": "1.0.0",
            "verification_status": verification_status,
            "source_tier": "INTERNAL_PROJECT_DATA",
            "origin_category": "INTERNAL_SYNTHETIC_DATASET",
            "reliability_level": "INTERNAL_OPERATIONAL",
        }
        if has_provenance
        else {}
    )
    return RetrievalHit(
        document_id=chunk_id,
        knowledge_id=f"k_{chunk_id}" if has_provenance else None,
        source_id=source_id if has_provenance else None,
        chunk_id=chunk_id,
        content=content,
        metadata=meta,
        final_rank=1,
        retrieval_method="hybrid",
        verification_status=verification_status if has_provenance else None,
        is_verified_evidence=(verification_status == "verified"),
    )


def test_external_claim_and_wrong_quarter_are_not_supported_by_related_internal_sources():
    hit = _hit(chunk_id="c", source_id="internal", content="Q2 2026 Galaxy S26 TikTok campaign results.")
    evaluator = AbstentionEvaluator()
    external = "What is the verified national smartphone market share in 2026?"
    query = "What were Q1 2026 Galaxy S26 TikTok campaign results?"
    response = RetrievalResponse(query=query, retrieval_mode="hybrid", results=[hit], total_results=1)
    assert evaluator.evaluate(query=external, retrieval_response=response).status == AbstentionStatus.REQUIRES_EXTERNAL_DATA
    decision = evaluator.evaluate(query=query, retrieval_response=response)
    assert not decision.can_answer
    assert "QUERY_TEMPORAL_SCOPE_ABSENT" in decision.reason_codes


def test_abstention_sufficient_and_partial_evidence():
    ev = AbstentionEvaluator()
    h1 = _hit(chunk_id="c1", source_id="s1", content="TikTok Galaxy S26 campaign focuses on AI camera.")
    resp = RetrievalResponse(query="TikTok Galaxy S26 campaign", retrieval_mode="hybrid", results=[h1], total_results=1)
    cits = CitationBuilder.from_retrieval_hits([h1])
    store = {"c1": {"source_id": "s1", "text": h1.content, "version": "1.0.0", "verification_status": "verified"}}

    # Full coverage -> SUFFICIENT_EVIDENCE
    val_full = CitationValidator().validate(
        citations=cits,
        chunk_store=store,
        claims=[ClaimRecord(claim_id="cl1", text="TikTok Galaxy S26 uses AI camera.", citation_ids=[cits[0].citation_id])],
    )
    dec_full = ev.evaluate(query="TikTok Galaxy S26 campaign", retrieval_response=resp, validation_summary=val_full)
    assert dec_full.status == AbstentionStatus.SUFFICIENT_EVIDENCE
    assert dec_full.can_answer is True

    # Partial claim coverage -> PARTIAL_EVIDENCE
    val_part = CitationValidator().validate(
        citations=cits,
        chunk_store=store,
        claims=[
            ClaimRecord(claim_id="cl1", text="TikTok Galaxy S26 uses AI camera.", citation_ids=[cits[0].citation_id]),
            ClaimRecord(claim_id="cl2", text="Competitor margin is 45%.", citation_ids=[]),
        ],
    )
    dec_part = ev.evaluate(query="TikTok Galaxy S26 campaign", retrieval_response=resp, validation_summary=val_part)
    assert dec_part.status == AbstentionStatus.PARTIAL_EVIDENCE
    assert dec_part.can_answer is True
    assert dec_part.missing_information


def test_abstention_insufficient_unsupported_external_invalid_and_conflicting():
    ev = AbstentionEvaluator()

    # 1. INSUFFICIENT_EVIDENCE
    empty_resp = RetrievalResponse(query="Unknown brand playbook", retrieval_mode="hybrid", results=[], total_results=0)
    dec_ins = ev.evaluate(query="Unknown brand playbook", retrieval_response=empty_resp)
    assert dec_ins.status == AbstentionStatus.INSUFFICIENT_EVIDENCE
    assert dec_ins.can_answer is False

    # 2. UNSUPPORTED_BY_DATA
    dec_unsup = ev.evaluate(query="What is AOV and CTR?", retrieval_response=empty_resp)
    assert dec_unsup.status == AbstentionStatus.UNSUPPORTED_BY_DATA
    assert dec_unsup.can_answer is False
    assert "metric.aov" in dec_unsup.reason_codes

    # 3. REQUIRES_EXTERNAL_DATA
    dec_ext = ev.evaluate(query="Run PESTEL and market share analysis", retrieval_response=empty_resp)
    assert dec_ext.status == AbstentionStatus.REQUIRES_EXTERNAL_DATA
    assert dec_ext.can_answer is False

    # 4. INVALID_EVIDENCE (incomplete provenance or failed benchmark)
    bad_prov_hit = _hit(chunk_id="c_bad", source_id="s_bad", content="Some text", has_provenance=False)
    bad_prov_resp = RetrievalResponse(query="Some text", retrieval_mode="hybrid", results=[bad_prov_hit], total_results=1)
    dec_inv = ev.evaluate(query="Some text", retrieval_response=bad_prov_resp)
    assert dec_inv.status == AbstentionStatus.INVALID_EVIDENCE
    assert dec_inv.can_answer is False

    bm_resp = RetrievalResponse(
        query="TikTok benchmark",
        retrieval_mode="hybrid",
        results=[],
        retrieval_trace=RetrievalTrace(selected_knowledge_types=["BENCHMARK"]),
    )
    dec_bm = ev.evaluate(query="TikTok benchmark", retrieval_response=bm_resp)
    assert dec_bm.status == AbstentionStatus.INVALID_EVIDENCE

    # 5. CONFLICTING_EVIDENCE
    h_pos = _hit(chunk_id="c_p", source_id="s_1", content="TikTok campaign budget should increase by 20% for Galaxy S26.")
    h_neg = _hit(chunk_id="c_n", source_id="s_2", content="TikTok campaign budget should decrease and avoid Galaxy S26 spend.")
    conf_resp = RetrievalResponse(query="TikTok Galaxy S26 budget", retrieval_mode="hybrid", results=[h_pos, h_neg], total_results=2)
    dec_conf = ev.evaluate(query="TikTok Galaxy S26 budget", retrieval_response=conf_resp)
    assert dec_conf.status == AbstentionStatus.CONFLICTING_EVIDENCE
    assert dec_conf.can_answer is False
    assert len(dec_conf.conflicting_evidence) == 1


def test_def05_unsupported_metrics_cpa_cac_true_profit_roas_and_temporal_scope_conflicts():
    ev = AbstentionEvaluator()
    empty_resp = RetrievalResponse(query="metric check", retrieval_mode="hybrid", results=[], total_results=0)

    # CPA, CAC, true profit, verified ROAS without attribution -> UNSUPPORTED_BY_DATA
    for q in (
        "What is CPA for Galaxy S26?",
        "Calculate CAC across campaigns",
        "What is true profit for Q1 2026?",
        "What is verified ROAS with actual spend and multi-touch attribution?",
    ):
        dec = ev.evaluate(query=q, retrieval_response=empty_resp)
        assert dec.status == AbstentionStatus.UNSUPPORTED_BY_DATA, f"Failed for query: {q}"
        assert dec.can_answer is False

    # Same metric, different time periods (Q1 2025 vs Q1 2026) -> NOT conflicting
    h_2025 = _hit(chunk_id="c_25", source_id="s_25", content="In Q1 2025 TikTok campaign conversions increased by 15%.")
    h_2026 = _hit(chunk_id="c_26", source_id="s_26", content="In Q1 2026 TikTok campaign conversions decreased by 10%.")
    diff_period_resp = RetrievalResponse(query="TikTok conversions trend", retrieval_mode="hybrid", results=[h_2025, h_2026], total_results=2)
    dec_diff_period = ev.evaluate(query="TikTok conversions trend", retrieval_response=diff_period_resp)
    assert dec_diff_period.status != AbstentionStatus.CONFLICTING_EVIDENCE

    # Same metric, same period, contradicting values -> CONFLICTING_EVIDENCE
    h_same_a = _hit(chunk_id="c_sa", source_id="s_a", content="In Q1 2026 TikTok campaign conversions increased by 15%.")
    h_same_b = _hit(chunk_id="c_sb", source_id="s_b", content="In Q1 2026 TikTok campaign conversions decreased by 10%.")
    same_period_resp = RetrievalResponse(query="TikTok Q1 2026 conversions", retrieval_mode="hybrid", results=[h_same_a, h_same_b], total_results=2)
    dec_same_period = ev.evaluate(query="TikTok Q1 2026 conversions", retrieval_response=same_period_resp)
    assert dec_same_period.status == AbstentionStatus.CONFLICTING_EVIDENCE

    # Different market or channel -> NOT conflicting
    h_vn = _hit(chunk_id="c_vn", source_id="s_vn", content="In Vietnam TikTok conversions increased by 20%.")
    h_us = _hit(chunk_id="c_us", source_id="s_us", content="In US Facebook conversions decreased by 5%.")
    diff_scope_resp = RetrievalResponse(query="conversions by market", retrieval_mode="hybrid", results=[h_vn, h_us], total_results=2)
    dec_diff_scope = ev.evaluate(query="conversions by market", retrieval_response=diff_scope_resp)
    assert dec_diff_scope.status != AbstentionStatus.CONFLICTING_EVIDENCE

    # Different metric definitions (ASP vs AOV) -> NOT conflicting
    h_asp = _hit(chunk_id="c_asp", source_id="s_asp", content="In 2026 ASP increased to 15000000 VND.")
    h_aov = _hit(chunk_id="c_aov", source_id="s_aov", content="In 2026 AOV decreased to 12000000 VND.")
    diff_metric_resp = RetrievalResponse(query="ASP and AOV", retrieval_mode="hybrid", results=[h_asp, h_aov], total_results=2)
    dec_diff_metric = ev.evaluate(query="ASP and AOV", retrieval_response=diff_metric_resp)
    assert dec_diff_metric.status != AbstentionStatus.CONFLICTING_EVIDENCE


def test_aud2_06_roas_conceptual_vs_actual_and_methodology_conflicts():
    ev = AbstentionEvaluator()
    empty_resp = RetrievalResponse(query="roas", retrieval_mode="hybrid", results=[], total_results=0)

    # 1. Plain "What is ROAS?" with empty results surfaces roas_proxy limitations
    dec_plain = ev.evaluate(query="What is ROAS?", retrieval_response=empty_resp)
    assert dec_plain.status == AbstentionStatus.INSUFFICIENT_EVIDENCE
    assert "ROAS_PROXY_LIMITATIONS_APPLICABLE" in dec_plain.reason_codes
    assert any("roas_proxy" in m.lower() or "budget" in m.lower() for m in dec_plain.missing_information)

    # 2. Calculating ROAS without actual spend/attribution -> UNSUPPORTED_BY_DATA
    dec_calc = ev.evaluate(query="Calculate ROAS for campaigns", retrieval_response=empty_resp)
    assert dec_calc.status == AbstentionStatus.UNSUPPORTED_BY_DATA
    assert dec_calc.can_answer is False

    # 3. Conceptual definition query with verified knowledge -> SUFFICIENT_EVIDENCE
    h_def = _hit(chunk_id="c_def", source_id="s_def", content="ROAS is defined as attributed revenue divided by actual advertising spend.")
    def_resp = RetrievalResponse(query="What is the definition of ROAS?", retrieval_mode="hybrid", results=[h_def], total_results=1)
    dec_def = ev.evaluate(query="What is the definition of ROAS?", retrieval_response=def_resp)
    assert dec_def.status == AbstentionStatus.SUFFICIENT_EVIDENCE
    assert dec_def.can_answer is True

    # 4. Different measurement methodology (last-click vs multi-touch / 7-day vs 30-day) -> NOT conflicting
    h_lc = _hit(chunk_id="c_lc", source_id="s_lc", content="In Q1 2026 last-click attribution conversions increased to 1200.")
    h_mt = _hit(chunk_id="c_mt", source_id="s_mt", content="In Q1 2026 multi-touch attribution conversions decreased to 950.")
    meth_resp = RetrievalResponse(query="Q1 2026 conversions", retrieval_mode="hybrid", results=[h_lc, h_mt], total_results=2)
    dec_meth = ev.evaluate(query="Q1 2026 conversions", retrieval_response=meth_resp)
    assert dec_meth.status != AbstentionStatus.CONFLICTING_EVIDENCE
