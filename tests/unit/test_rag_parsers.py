from __future__ import annotations

import docx
import openpyxl
import pytest

from src.rag.parsers import (
    CsvParser,
    DocumentParserRegistry,
    DocxParser,
    MarkdownParser,
    ParserError,
    StructuredYamlParser,
    TxtParser,
    XlsxParser,
)


def test_txt_and_markdown_parsers_preserve_structure(tmp_path):
    txt_file = tmp_path / "playbook.txt"
    txt_file.write_text("Di Dong Viet Brand Playbook.\n\nFocus on TikTok AI camera storytelling.", encoding="utf-8")

    md_file = tmp_path / "strategy.md"
    md_file.write_text(
        "# Brand Strategy\n"
        "Top level intro.\n\n"
        "## TikTok Channel\n"
        "Creator tone-of-voice.\n\n"
        "```python\n"
        "# this comment inside code fence is NOT a heading\n"
        "x = 1\n"
        "```\n\n"
        "### Hooks\n"
        "Start with a 3-second visual hook.",
        encoding="utf-8",
    )

    registry = DocumentParserRegistry()
    raw_txt = registry.parse(txt_file)
    assert raw_txt.file_format == "txt"
    assert len(raw_txt.sections) == 1
    assert raw_txt.sections[0].kind == "prose"

    raw_md = registry.parse(md_file)
    assert raw_md.file_format == "md"
    paths = [s.section_path for s in raw_md.sections]
    assert "Brand Strategy" in paths
    assert "Brand Strategy > TikTok Channel" in paths
    assert "Brand Strategy > TikTok Channel > Hooks" in paths
    assert not any("NOT a heading" == s.heading for s in raw_md.sections)


def test_csv_and_xlsx_parsers_preserve_headers_and_sheets(tmp_path):
    csv_file = tmp_path / "campaigns.csv"
    lines = ["campaign_name,channel,budget"] + [f"Camp_{i},TikTok,{1000 + i}" for i in range(1, 21)]
    csv_file.write_text("\n".join(lines), encoding="utf-8")

    xlsx_file = tmp_path / "workbook.xlsx"
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Q1_Sales"
    ws1.append(["model_name", "units_sold", "asp"])
    for idx in range(1, 19):
        ws1.append([f"Phone_{idx}", idx * 10, 20000000])
    ws2 = wb.create_sheet("EmptySheet")
    assert ws2.title == "EmptySheet"
    ws3 = wb.create_sheet("Channels")
    ws3.append(["channel", "status"])
    ws3.append(["TikTok", "active"])
    wb.save(xlsx_file)
    wb.close()

    registry = DocumentParserRegistry()
    raw_csv = registry.parse(csv_file)
    assert raw_csv.file_format == "csv"
    assert len(raw_csv.sections) == 2  # 15 + 5 rows
    assert raw_csv.sections[0].headers == ["campaign_name", "channel", "budget"]
    assert "| campaign_name | channel | budget |" in raw_csv.sections[1].content
    assert raw_csv.sections[0].row_start == 1 and raw_csv.sections[0].row_end == 15
    assert raw_csv.sections[1].row_start == 16 and raw_csv.sections[1].row_end == 20

    raw_xlsx = registry.parse(xlsx_file)
    assert raw_xlsx.file_format == "xlsx"
    assert any("EmptySheet" in w for w in raw_xlsx.parser_warnings)
    sheet_names = [s.sheet_name for s in raw_xlsx.sections]
    assert sheet_names.count("Q1_Sales") == 2
    assert "Channels" in sheet_names
    assert "| model_name | units_sold | asp |" in raw_xlsx.sections[1].content


def test_docx_and_yaml_parsers(tmp_path):
    docx_file = tmp_path / "brief.docx"
    doc = docx.Document()
    doc.add_heading("Campaign Brief", level=1)
    doc.add_paragraph("Target Gen Z creators on TikTok.")
    doc.add_heading("KPIs", level=2)
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Status"
    table.cell(1, 0).text = "ASP"
    table.cell(1, 1).text = "SUPPORTED"
    doc.save(docx_file)

    yaml_file = tmp_path / "knowledge.yaml"
    yaml_file.write_text(
        """
items:
  - knowledge_id: concept.test_asp
    name: Average Selling Price
    knowledge_type: CONCEPT
    domain: pricing_strategy
    category: pricing
    description: Realized revenue per unit sold.
    definition: revenue / units_sold
    source: Retail Analytics
    author_or_organization: Analytics Team
    reliability_level: PEER_REVIEWED_OR_ESTABLISHED
    source_tier: ACADEMIC_EDUCATIONAL
    origin_category: ESTABLISHED_DOMAIN_KNOWLEDGE
    verification_status: verified
""",
        encoding="utf-8",
    )

    registry = DocumentParserRegistry()
    raw_docx = registry.parse(docx_file)
    assert raw_docx.file_format == "docx"
    assert any(s.kind == "docx_paragraph" and "Campaign Brief" in s.section_path for s in raw_docx.sections)
    assert any(s.kind == "docx_table" and "| Metric | Status |" in s.content for s in raw_docx.sections)

    raw_yaml = registry.parse(yaml_file)
    assert raw_yaml.file_format == "yaml"
    assert len(raw_yaml.sections) == 1
    assert raw_yaml.sections[0].kind == "yaml_knowledge_item"
    assert raw_yaml.sections[0].structured_item["knowledge_id"] == "concept.test_asp"


def test_parser_error_handling_and_quarantine(tmp_path):
    registry = DocumentParserRegistry(max_file_size_bytes=512)

    empty_txt = tmp_path / "empty.txt"
    empty_txt.write_text("", encoding="utf-8")
    with pytest.raises(ParserError, match="0 bytes"):
        registry.parse(empty_txt)

    big_txt = tmp_path / "too_big.txt"
    big_txt.write_text("A" * 1024, encoding="utf-8")
    with pytest.raises(ParserError, match="exceeds limit"):
        registry.parse(big_txt)

    bad_ext = tmp_path / "archive.zip"
    bad_ext.write_bytes(b"PK\x03\x04")
    with pytest.raises(ParserError, match="Unsupported file format"):
        registry.parse(bad_ext)

    bad_yaml = tmp_path / "quarantine_violation.yaml"
    bad_yaml.write_text(
        """
items:
  - knowledge_id: bad.llm
    name: Unverified LLM Claim
    knowledge_type: CONCEPT
    domain: brand_management
    category: test
    description: desc
    definition: defn
    source: LLM
    author_or_organization: LLM
    reliability_level: VERIFIED_AUTHORITATIVE
    source_tier: LLM_GENERATED
    origin_category: UNVERIFIED_OR_LLM_GENERATED
    verification_status: verified
""",
        encoding="utf-8",
    )
    with pytest.raises(ParserError, match="Schema validation failed"):
        DocumentParserRegistry().parse(bad_yaml)
