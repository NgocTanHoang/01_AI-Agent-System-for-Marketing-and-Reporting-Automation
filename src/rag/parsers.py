from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path
from typing import Any, Protocol

import docx
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import openpyxl
import yaml
from pydantic import TypeAdapter, ValidationError

from src.core.knowledge.schemas import KnowledgeItem
from src.rag.schemas import ParsedSection, RawDocument

_KNOWLEDGE_LIST_ADAPTER = TypeAdapter(list[KnowledgeItem])


class ParserError(Exception):
    """Raised when extraction or format validation fails."""


def _read_text_with_fallback(path: Path) -> tuple[str, str]:
    raw_bytes = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1258"):
        try:
            return raw_bytes.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ParserError(f"Unable to decode '{path.name}' as UTF-8 or CP1258.")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _format_markdown_table(headers: list[str], rows: list[list[str]], *, context_label: str = "") -> str:
    safe_headers = [h.replace("|", "\\|").strip() or f"col_{idx + 1}" for idx, h in enumerate(headers)]
    lines: list[str] = []
    if context_label:
        lines.append(f"[{context_label}]")
    lines.append("| " + " | ".join(safe_headers) + " |")
    lines.append("| " + " | ".join("---" for _ in safe_headers) + " |")
    width = len(safe_headers)
    for row in rows:
        padded = [(str(row[i]) if i < len(row) else "").replace("|", "\\|").replace("\n", " ").strip() for i in range(width)]
        lines.append("| " + " | ".join(padded) + " |")
    return "\n".join(lines)


class BaseFormatParser(Protocol):
    supported_extensions: tuple[str, ...]

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument: ...


class TxtParser:
    supported_extensions = (".txt",)

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        text, encoding = _read_text_with_fallback(path)
        if not text.strip():
            raise ParserError(f"TXT file '{path.name}' is empty.")
        section = ParsedSection(
            section_path=path.stem,
            heading=path.stem,
            content=text.strip(),
            kind="prose",
        )
        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="txt",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=[section],
            raw_text=text,
            encoding_used=encoding,
        )


class MarkdownParser:
    supported_extensions = (".md", ".markdown")
    _HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        text, encoding = _read_text_with_fallback(path)
        if not text.strip():
            raise ParserError(f"Markdown file '{path.name}' is empty.")

        sections: list[ParsedSection] = []
        heading_stack: list[tuple[int, str]] = []
        buffer: list[str] = []
        in_code_fence = False

        def _flush() -> None:
            body = "\n".join(buffer).strip()
            buffer.clear()
            if not body:
                return
            section_path = " > ".join(title for _, title in heading_stack) if heading_stack else path.stem
            current_heading = heading_stack[-1][1] if heading_stack else path.stem
            sections.append(
                ParsedSection(
                    section_path=section_path,
                    heading=current_heading,
                    content=body,
                    kind="markdown_section",
                )
            )

        for raw_line in text.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_code_fence = not in_code_fence
                buffer.append(raw_line)
                continue

            if not in_code_fence:
                match = self._HEADING_RE.match(stripped)
                if match:
                    _flush()
                    level = len(match.group(1))
                    title = match.group(2).strip()
                    while heading_stack and heading_stack[-1][0] >= level:
                        heading_stack.pop()
                    heading_stack.append((level, title))
                    continue
            buffer.append(raw_line)

        _flush()
        if not sections:
            raise ParserError(f"Markdown file '{path.name}' contains no extractable content.")

        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="md",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=sections,
            raw_text=text,
            encoding_used=encoding,
        )


class CsvParser:
    supported_extensions = (".csv",)

    def __init__(self, *, rows_per_group: int = 15, max_rows: int = 50_000) -> None:
        self.rows_per_group = rows_per_group
        self.max_rows = max_rows

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        text, encoding = _read_text_with_fallback(path)
        if not text.strip():
            raise ParserError(f"CSV file '{path.name}' is empty.")

        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel  # type: ignore[assignment]

        reader = csv.reader(io.StringIO(text), dialect=dialect)
        try:
            headers = [cell.strip() for cell in next(reader)]
        except StopIteration as exc:
            raise ParserError(f"CSV file '{path.name}' has no header row.") from exc

        if not any(headers):
            raise ParserError(f"CSV file '{path.name}' has an empty header row.")

        rows: list[list[str]] = []
        for idx, row in enumerate(reader, start=1):
            if idx > self.max_rows:
                raise ParserError(f"CSV file '{path.name}' exceeds max row limit ({self.max_rows}).")
            if any(str(cell).strip() for cell in row):
                rows.append([str(cell).strip() for cell in row])

        if not rows:
            raise ParserError(f"CSV file '{path.name}' has headers but zero data rows.")

        sections: list[ParsedSection] = []
        for start in range(0, len(rows), self.rows_per_group):
            group = rows[start : start + self.rows_per_group]
            row_start = start + 1
            row_end = start + len(group)
            context_label = f"CSV:{path.name} | rows {row_start}-{row_end}"
            table_text = _format_markdown_table(headers, group, context_label=context_label)
            sections.append(
                ParsedSection(
                    section_path=f"{path.stem} > rows {row_start}-{row_end}",
                    heading=f"{path.name} (rows {row_start}-{row_end})",
                    content=table_text,
                    kind="csv_table",
                    row_start=row_start,
                    row_end=row_end,
                    headers=headers,
                )
            )

        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="csv",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=sections,
            raw_text="\n\n".join(s.content for s in sections),
            encoding_used=encoding,
        )


class XlsxParser:
    supported_extensions = (".xlsx",)

    def __init__(self, *, rows_per_group: int = 15, max_rows_per_sheet: int = 50_000) -> None:
        self.rows_per_group = rows_per_group
        self.max_rows_per_sheet = max_rows_per_sheet

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as exc:
            raise ParserError(f"Failed to open XLSX workbook '{path.name}': {exc}") from exc

        sections: list[ParsedSection] = []
        warnings: list[str] = []
        try:
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                row_iter = ws.iter_rows(values_only=True)
                headers: list[str] | None = None
                sheet_rows: list[list[str]] = []
                row_count = 0

                for raw_row in row_iter:
                    values = ["" if v is None else str(v).strip() for v in raw_row]
                    if not any(values):
                        continue
                    if headers is None:
                        headers = [val or f"col_{i + 1}" for i, val in enumerate(values)]
                        continue
                    row_count += 1
                    if row_count > self.max_rows_per_sheet:
                        raise ParserError(
                            f"XLSX sheet '{sheet_name}' in '{path.name}' exceeds max row limit ({self.max_rows_per_sheet})."
                        )
                    sheet_rows.append(values)

                if headers is None or not sheet_rows:
                    warnings.append(f"Skipped empty or header-only worksheet '{sheet_name}'.")
                    continue

                for start in range(0, len(sheet_rows), self.rows_per_group):
                    group = sheet_rows[start : start + self.rows_per_group]
                    row_start = start + 1
                    row_end = start + len(group)
                    context_label = f"Sheet:{sheet_name} | rows {row_start}-{row_end}"
                    table_text = _format_markdown_table(headers, group, context_label=context_label)
                    sections.append(
                        ParsedSection(
                            section_path=f"Sheet:{sheet_name} > rows {row_start}-{row_end}",
                            heading=f"{sheet_name} (rows {row_start}-{row_end})",
                            content=table_text,
                            kind="xlsx_sheet",
                            sheet_name=sheet_name,
                            row_start=row_start,
                            row_end=row_end,
                            headers=headers,
                        )
                    )
        finally:
            wb.close()

        if not sections:
            raise ParserError(f"XLSX workbook '{path.name}' contains no non-empty data worksheets.")

        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="xlsx",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=sections,
            raw_text="\n\n".join(s.content for s in sections),
            encoding_used="binary",
            parser_warnings=warnings,
        )


class DocxParser:
    supported_extensions = (".docx",)

    @staticmethod
    def _heading_level(style_name: str | None) -> int | None:
        if not style_name:
            return None
        match = re.match(r"Heading\s*(\d+)", style_name.strip(), re.IGNORECASE)
        return int(match.group(1)) if match else None

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        try:
            document = docx.Document(str(path))
        except Exception as exc:
            raise ParserError(f"Failed to open DOCX file '{path.name}': {exc}") from exc

        sections: list[ParsedSection] = []
        heading_stack: list[tuple[int, str]] = []
        para_buffer: list[str] = []

        def _flush_paragraphs() -> None:
            text = "\n\n".join(para_buffer).strip()
            para_buffer.clear()
            if not text:
                return
            sec_path = " > ".join(title for _, title in heading_stack) if heading_stack else path.stem
            heading = heading_stack[-1][1] if heading_stack else path.stem
            sections.append(
                ParsedSection(
                    section_path=sec_path,
                    heading=heading,
                    content=text,
                    kind="docx_paragraph",
                )
            )

        body = document.element.body
        for child in body.iterchildren():
            if isinstance(child, CT_P):
                para = Paragraph(child, document)
                text = para.text.strip()
                if not text:
                    continue
                style_name = para.style.name if para.style is not None else ""
                level = self._heading_level(style_name)
                if level is not None:
                    _flush_paragraphs()
                    while heading_stack and heading_stack[-1][0] >= level:
                        heading_stack.pop()
                    heading_stack.append((level, text))
                else:
                    para_buffer.append(text)
            elif isinstance(child, CT_Tbl):
                _flush_paragraphs()
                table = Table(child, document)
                raw_rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                non_empty_rows = [r for r in raw_rows if any(r)]
                if not non_empty_rows:
                    continue
                headers = non_empty_rows[0]
                data_rows = non_empty_rows[1:] if len(non_empty_rows) > 1 else [non_empty_rows[0]]
                sec_path = " > ".join(title for _, title in heading_stack) if heading_stack else path.stem
                table_md = _format_markdown_table(headers, data_rows, context_label=f"DOCX Table | {sec_path}")
                sections.append(
                    ParsedSection(
                        section_path=f"{sec_path} > Table",
                        heading=f"{sec_path} Table",
                        content=table_md,
                        kind="docx_table",
                        headers=headers,
                        row_start=1,
                        row_end=len(data_rows),
                    )
                )

        _flush_paragraphs()
        if not sections:
            raise ParserError(f"DOCX file '{path.name}' contains no extractable paragraphs or tables.")

        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="docx",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=sections,
            raw_text="\n\n".join(s.content for s in sections),
            encoding_used="binary",
        )


class StructuredYamlParser:
    supported_extensions = (".yaml", ".yml")

    @staticmethod
    def _render_item_text(item: KnowledgeItem) -> str:
        parts = [
            f"Knowledge ID: {item.knowledge_id}",
            f"Name: {item.name}",
            f"Type: {item.knowledge_type.value} | Domain: {item.domain.value} | Category: {item.category}",
            f"Description: {item.description}",
            f"Definition: {item.definition}",
        ]
        if item.applicability:
            parts.append("Applicability: " + "; ".join(item.applicability))
        if item.prerequisites:
            parts.append("Prerequisites: " + "; ".join(item.prerequisites))
        if item.limitations:
            parts.append("Limitations: " + "; ".join(item.limitations))
        if hasattr(item, "expression"):
            parts.append(f"Formula Expression: {item.expression} (Units: {item.units})")
        if hasattr(item, "steps"):
            parts.append("Steps: " + " -> ".join(item.steps))
        if hasattr(item, "condition") and hasattr(item, "recommended_action"):
            parts.append(f"Rule Condition: {item.condition} | Action: {item.recommended_action}")
        if hasattr(item, "data_availability"):
            parts.append(f"Data Availability: {item.data_availability.value}")
        parts.append(f"Source: {item.source} (Verification: {item.verification_status.value}, Reliability: {item.reliability_level.value})")
        return "\n".join(parts)

    def parse(self, path: Path, content_hash: str, file_size: int) -> RawDocument:
        text, encoding = _read_text_with_fallback(path)
        if not text.strip():
            raise ParserError(f"YAML file '{path.name}' is empty.")

        try:
            raw_obj = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ParserError(f"Invalid YAML syntax in '{path.name}': {exc}") from exc

        if not isinstance(raw_obj, dict) or "items" not in raw_obj:
            raise ParserError(f"Marketing knowledge YAML '{path.name}' must be a mapping containing 'items'.")

        raw_items = raw_obj.get("items") or []
        if not isinstance(raw_items, list) or not raw_items:
            raise ParserError(f"Marketing knowledge YAML '{path.name}' has an empty 'items' list.")

        try:
            parsed_items = _KNOWLEDGE_LIST_ADAPTER.validate_python(raw_items)
        except ValidationError as exc:
            raise ParserError(f"Schema validation failed for '{path.name}': {exc}") from exc

        sections: list[ParsedSection] = []
        for item in parsed_items:
            sections.append(
                ParsedSection(
                    section_path=f"{item.knowledge_type.value} > {item.knowledge_id}",
                    heading=item.name,
                    content=self._render_item_text(item),
                    kind="yaml_knowledge_item",
                    structured_item=item.model_dump(mode="json"),
                )
            )

        return RawDocument(
            source_path=str(path),
            source_name=path.name,
            file_format="yaml",
            content_hash=content_hash,
            file_size_bytes=file_size,
            sections=sections,
            raw_text="\n\n".join(s.content for s in sections),
            encoding_used=encoding,
        )


class DocumentParserRegistry:
    """Dispatches source files to format-specific parsers with size and format guardrails."""

    def __init__(self, *, max_file_size_bytes: int = 10 * 1024 * 1024) -> None:
        self.max_file_size_bytes = max_file_size_bytes
        self._parsers: dict[str, Any] = {}
        for parser in (
            TxtParser(),
            MarkdownParser(),
            CsvParser(),
            XlsxParser(),
            DocxParser(),
            StructuredYamlParser(),
        ):
            for ext in parser.supported_extensions:
                self._parsers[ext] = parser

    def supported_formats(self) -> list[str]:
        return sorted(self._parsers.keys())

    def parse(self, source_path: str | Path) -> RawDocument:
        path = Path(source_path)
        if not path.exists() or not path.is_file():
            raise ParserError(f"Source file not found: '{path}'")

        file_size = path.stat().st_size
        if file_size == 0:
            raise ParserError(f"Source file '{path.name}' is 0 bytes.")
        if file_size > self.max_file_size_bytes:
            raise ParserError(
                f"Source file '{path.name}' ({file_size} bytes) exceeds limit ({self.max_file_size_bytes} bytes)."
            )

        ext = path.suffix.lower()
        parser = self._parsers.get(ext)
        if parser is None:
            raise ParserError(f"Unsupported file format '{ext}' for '{path.name}'.")

        content_hash = _sha256_file(path)
        return parser.parse(path, content_hash, file_size)
