from __future__ import annotations

from pathlib import Path

import fitz
from fastapi.testclient import TestClient

import app as app_mod
from src.core.repository import DatabaseTool


def test_export_report_pdf_multipage_unicode_and_clean(tmp_path: Path, monkeypatch):
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)
    report_file = processed_dir / "report_pdf001_20261224_001000.md"
    report_file.write_text("# AI Marketing Intelligence Report\n\n## 1. Tóm tắt điều hành\n- Nội dung thử nghiệm.\n", encoding="utf-8")

    repo = DatabaseTool(
        db_path=app_mod.REPOSITORY.db_path,
        processed_dir=processed_dir,
    )
    monkeypatch.setattr(app_mod, "REPOSITORY", repo)

    client = TestClient(app_mod.app)
    resp = client.get(f"/api/report/{report_file.stem}/pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "attachment;" in resp.headers["content-disposition"]
    assert len(resp.content) > 5000

    doc = fitz.open(stream=resp.content, filetype="pdf")
    assert len(doc) >= 2
    full_text = "\n".join(page.get_text("text") for page in doc)
    doc.close()

    assert "Doanh thu" in full_text
    assert "Trang 1 /" in full_text
    assert "ROI TB" in full_text and "theo 8 kênh truyền thông" in full_text
    assert "Hiệu quả chuyển đổi theo 8 kênh" not in full_text
    assert "doanh thu Không khả dụng" not in full_text
    assert "partial month" in full_text or "tháng thiếu ngày" in full_text
    for sec in ("1.", "2.", "3.", "4.", "5.", "6.", "7."):
        assert sec in full_text
    assert "## " not in full_text
    assert "**" not in full_text
    assert "[CIT:" not in full_text


def test_pdf_deterministic_fallback_has_four_priority_actions(tmp_path: Path):
    from src.core.pdf_report import build_executive_pdf

    repo = DatabaseTool(db_path=app_mod.REPOSITORY.db_path, processed_dir=tmp_path / "processed")
    pdf_bytes = build_executive_pdf(
        report_record={"id": "det001", "run_id": "det001", "user_query": "Kiểm thử hành động"},
        dashboard_data=None,
        repository=repo,
        pipeline=None,
    )
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    assert len(doc) == 4
    ghost_fills = []
    for pno, page in enumerate(doc, 1):
        for d in page.get_drawings():
            fill = d.get("fill")
            if fill and all(abs(c - v) < 0.02 for c, v in zip(fill, (0.973, 0.98, 0.988))):
                ghost_fills.append((pno, d["rect"]))
    assert ghost_fills == []
    full_text = "\n".join(page.get_text("text") for page in doc)
    doc.close()
    normalized = " ".join(full_text.split())
    assert "Product & Growth" in normalized
    assert "Retail & Pricing" in normalized
    assert "doanh thu Không khả dụng" not in normalized
    assert "≥" in normalized
    assert "đã tách Organic" in normalized
