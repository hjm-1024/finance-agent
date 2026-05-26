"""다양한 포맷(PDF/DOCX/XLSX/MD/TXT)을 통일된 텍스트로 로드.

각 로더는 (text, doctype) 를 반환. text 는 LangChain splitter 가 그대로 받을 수 있는
일반 문자열. XLSX 는 시트별로 헤더 + 행을 "key: value" 형태로 직렬화한다.
"""
from __future__ import annotations

from pathlib import Path


SUPPORTED_EXTS = {".md", ".txt", ".pdf", ".docx", ".xlsx"}


def doctype_for(path: Path) -> str:
    ext = path.suffix.lower()
    return {
        ".md": "markdown",
        ".txt": "text",
        ".pdf": "pdf",
        ".docx": "docx",
        ".xlsx": "xlsx",
    }.get(ext, "unknown")


def load_text(path: Path) -> str:
    """파일 확장자에 맞춰 텍스트를 추출한다. 지원하지 않는 포맷은 빈 문자열."""
    ext = path.suffix.lower()
    if ext in {".md", ".txt"}:
        return path.read_text(encoding="utf-8")
    if ext == ".pdf":
        return _load_pdf(path)
    if ext == ".docx":
        return _load_docx(path)
    if ext == ".xlsx":
        return _load_xlsx(path)
    return ""


def _load_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            txt = page.extract_text() or ""
        except Exception:
            txt = ""
        txt = txt.strip()
        if txt:
            parts.append(f"[p.{i}]\n{txt}")
    return "\n\n".join(parts)


def _load_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style else ""
        if style.startswith("heading"):
            # heading 수준은 1~9 → markdown # 로 변환해 splitter 친화적으로
            level = "".join(ch for ch in style if ch.isdigit()) or "1"
            parts.append(f"{'#' * min(int(level), 4)} {text}")
        else:
            parts.append(text)

    for ti, table in enumerate(doc.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            rows.append(" | ".join(cells))
        if rows:
            parts.append(f"[table {ti}]\n" + "\n".join(rows))

    return "\n\n".join(parts)


def _load_xlsx(path: Path) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(path), data_only=True, read_only=True)
    parts: list[str] = []
    for sheet in wb.worksheets:
        rows_iter = sheet.iter_rows(values_only=True)
        try:
            header = next(rows_iter)
        except StopIteration:
            continue
        headers = [str(h).strip() if h is not None else f"col{i+1}" for i, h in enumerate(header)]
        parts.append(f"# {sheet.title}")
        for row in rows_iter:
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            pairs = []
            for h, v in zip(headers, row):
                if v is None or str(v).strip() == "":
                    continue
                pairs.append(f"{h}: {v}")
            if pairs:
                parts.append(" / ".join(pairs))
    return "\n".join(parts)
