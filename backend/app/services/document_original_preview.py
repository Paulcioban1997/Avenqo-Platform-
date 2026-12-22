"""Passive Office previews built from the original, never from extracted AI text.

No macros, formulas, external relationships, scripts or remote viewers execute.
Office pagination and fonts can differ; the unchanged file remains authoritative.
"""
from base64 import b64encode
from html import escape
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile


MAX_SOURCE = 25 * 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024
MAX_WORD_DRAWINGS = 200
MAX_WORD_IMAGE_PIXELS = 48_000_000
MAX_WORD_IMAGE_OUTPUT = 12 * 1024 * 1024


def _color(value: object) -> str:
    raw = str(value or "")[-6:]
    return "#" + raw if re.fullmatch(r"[0-9a-fA-F]{6}", raw) else "inherit"


def _image(raw: bytes) -> tuple[str, int, int]:
    from PIL import Image
    # Decode and re-encode only raster content. Never embed SVG/HTML from a file.
    with Image.open(BytesIO(raw)) as image:
        if image.width * image.height > 12_000_000:
            return "", 0, 0
        pixels = image.width * image.height
        output = BytesIO()
        image.convert("RGB").save(output, format="PNG")
    encoded = b64encode(output.getvalue()).decode("ascii")
    markup = '<img alt="" src="data:image/png;base64,' + encoded + '">'
    return markup, pixels, len(markup.encode("utf-8"))


def render_office_original(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".tiff", ".tif", ".webp"}:
        return _raster_preview(path)
    if suffix not in {".docx", ".xlsx", ".xlsm", ".xls"}:
        raise ValueError("unsupported_preview")
    if path.stat().st_size > MAX_SOURCE:
        raise ValueError("preview_too_large")
    if suffix != ".xls":
        with ZipFile(path) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_EXPANDED:
                raise ValueError("preview_too_large")
    if suffix == ".docx":
        content = _word(path)
    elif suffix == ".xls":
        content = _legacy_excel(path)
    else:
        _validate_excel_archive(path)
        content = _excel(path)
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            '<style>body{background:#e2e8f0;color:#111827;font:14px Arial;margin:0;padding:20px}'
            'section{background:white;padding:28px;margin:0 auto 24px;min-width:640px;max-width:1000px;overflow:auto}'
            'table{border-collapse:collapse}td,th{border:1px solid #cbd5e1;padding:5px;white-space:pre-wrap}'
            'th{background:#f1f5f9}img{max-width:100%;height:auto}p{white-space:pre-wrap;min-height:1em}'
            '</style></head><body>' + content + '</body></html>')


def render_image_preview_png(path: Path) -> bytes:
    """Safely convert TIFF/WEBP/PNG/JPEG raster originals to PNG bytes for browser preview."""
    from PIL import Image, ImageSequence
    if path.stat().st_size > MAX_SOURCE:
        raise ValueError("preview_too_large")
    with Image.open(path) as image:
        frames = list(ImageSequence.Iterator(image))[:1]
        frame = frames[0] if frames else image
        if frame.width * frame.height > MAX_WORD_IMAGE_PIXELS:
            raise ValueError("preview_too_large")
        output = BytesIO()
        frame.convert("RGB").save(output, format="PNG")
        return output.getvalue()


def _raster_preview(path: Path) -> str:
    encoded = b64encode(render_image_preview_png(path)).decode("ascii")
    return (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
        '<style>body{margin:0;padding:16px;background:#0f172a;display:flex;justify-content:center}'
        'img{max-width:100%;height:auto;background:#fff;box-shadow:0 8px 30px rgba(0,0,0,.4)}</style>'
        '</head><body><img alt="preview" src="data:image/png;base64,' + encoded + '"></body></html>'
    )


def _word(path: Path) -> str:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    doc = Document(str(path))
    remaining = 20_000
    image_cache: dict[str, tuple[str, int, int]] = {}
    drawing_count = image_pixels = image_output = 0

    def paragraph(item) -> str:
        nonlocal remaining, drawing_count, image_pixels, image_output
        pieces = []
        for run in item.runs:
            remaining -= 1
            if remaining < 0:
                raise ValueError("preview_too_large")
            styles = []
            if run.bold: styles.append("font-weight:bold")
            if run.italic: styles.append("font-style:italic")
            if run.underline: styles.append("text-decoration:underline")
            if run.font.size: styles.append(f"font-size:{min(run.font.size.pt, 100)}pt")
            if run.font.color.rgb: styles.append("color:" + _color(run.font.color.rgb))
            pieces.append('<span style="' + ";".join(styles) + '">' + escape(run.text) + '</span>')
            for node in run._element.iter(qn("a:blip")):
                drawing_count += 1
                if drawing_count > MAX_WORD_DRAWINGS:
                    raise ValueError("preview_too_large")
                identifier = node.get(qn("r:embed"))
                part = item.part.related_parts.get(identifier)
                if part and part.content_type in {"image/png", "image/jpeg"}:
                    cached = image_cache.get(identifier)
                    if cached is None:
                        cached = _image(part.blob)
                        image_cache[identifier] = cached
                        image_pixels += cached[1]
                    image_output += cached[2]
                    if image_pixels > MAX_WORD_IMAGE_PIXELS or image_output > MAX_WORD_IMAGE_OUTPUT:
                        raise ValueError("preview_too_large")
                    pieces.append(cached[0])
        alignment = {0: "left", 1: "center", 2: "right", 3: "justify"}.get(item.alignment, "left")
        return f'<p style="text-align:{alignment}">' + "".join(pieces) + '</p>'

    pieces = []
    for child in doc.element.body:
        if child.tag == qn("w:p"):
            pieces.append(paragraph(Paragraph(child, doc)))
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            pieces.append("<table>")
            for row in table.rows:
                pieces.append("<tr>" + "".join("<td>" + "".join(paragraph(p) for p in cell.paragraphs) + "</td>" for cell in row.cells) + "</tr>")
            pieces.append("</table>")
    return "<section>" + "".join(pieces) + "</section>"


def _validate_excel_archive(path: Path) -> None:
    """Reject sparse/merged-cell expansion before openpyxl allocates its grid."""
    import lxml.etree as etree
    from openpyxl.utils.cell import range_boundaries
    total_area = 0
    with ZipFile(path) as archive:
        sheets = [entry for entry in archive.infolist()
                  if entry.filename.startswith("xl/worksheets/") and entry.filename.endswith(".xml")]
        if len(sheets) > 100:
            raise ValueError("preview_too_large")
        for entry in sheets:
            if entry.file_size > 5 * 1024 * 1024:
                raise ValueError("preview_too_large")
            raw = archive.read(entry)
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise ValueError("unsafe_document")
            root = etree.fromstring(raw, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
            max_row = max_column = 0
            for node in root.iter():
                tag = etree.QName(node).localname
                ref = node.get("r" if tag == "c" else "ref") if tag in {"c", "dimension", "mergeCell"} else None
                if not ref:
                    continue
                first_col, first_row, last_col, last_row = range_boundaries(ref)
                if first_col is None or first_row is None or last_col is None or last_row is None:
                    raise ValueError("invalid_sheet_range")
                max_column = max(max_column, last_col)
                max_row = max(max_row, last_row)
                if max_row * max_column > 50_000:
                    raise ValueError("preview_too_large")
            total_area += max_row * max_column
            if total_area > 50_000:
                raise ValueError("preview_too_large")


def _excel(path: Path) -> str:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    workbook = load_workbook(path, data_only=False, keep_links=False)
    pieces = []
    try:
        if sum(sheet.max_row * sheet.max_column for sheet in workbook) > 50_000:
            raise ValueError("preview_too_large")
        for sheet in workbook:
            merged = {}
            hidden = set()
            for region in sheet.merged_cells.ranges:
                merged[(region.min_row, region.min_col)] = (region.max_row-region.min_row+1, region.max_col-region.min_col+1)
                hidden.update((r,c) for r in range(region.min_row,region.max_row+1) for c in range(region.min_col,region.max_col+1) if (r,c)!=(region.min_row,region.min_col))
            pieces.append("<section><h2>" + escape(sheet.title) + "</h2><table><tr><th></th>" + "".join("<th>" + get_column_letter(c) + "</th>" for c in range(1,sheet.max_column+1)) + "</tr>")
            for row in sheet:
                pieces.append(f"<tr><th>{row[0].row}</th>")
                for cell in row:
                    if (cell.row,cell.column) in hidden: continue
                    rows, columns = merged.get((cell.row,cell.column),(1,1))
                    styles = []
                    if cell.font.bold: styles.append("font-weight:bold")
                    if cell.font.italic: styles.append("font-style:italic")
                    if cell.font.sz: styles.append(f"font-size:{min(float(cell.font.sz),100)}pt")
                    if cell.font.color and cell.font.color.type == "rgb": styles.append("color:" + _color(cell.font.color.rgb))
                    if cell.fill.patternType == "solid" and cell.fill.fgColor.type == "rgb": styles.append("background:" + _color(cell.fill.fgColor.rgb))
                    if cell.alignment.horizontal in {"left","right","center","justify"}: styles.append("text-align:" + cell.alignment.horizontal)
                    # Keep formulas visible: never execute or invent missing cached values.
                    value = "" if cell.value is None else str(cell.value)
                    pieces.append(f'<td rowspan="{rows}" colspan="{columns}" style="' + ";".join(styles) + '">' + escape(value) + "</td>")
                pieces.append("</tr>")
            pieces.append("</table></section>")
    finally:
        workbook.close()
    return "".join(pieces)


def _legacy_excel(path: Path) -> str:
    import xlrd
    workbook = xlrd.open_workbook(str(path), on_demand=True)
    try:
        if sum(s.nrows*s.ncols for s in workbook.sheets()) > 50_000:
            raise ValueError("preview_too_large")
        return "".join("<section><h2>" + escape(sheet.name) + "</h2><table>" +
            "".join("<tr>" + "".join("<td>" + escape(str(v)) + "</td>" for v in sheet.row_values(r)) + "</tr>" for r in range(sheet.nrows)) +
            "</table></section>" for sheet in workbook.sheets())
    finally:
        workbook.release_resources()
