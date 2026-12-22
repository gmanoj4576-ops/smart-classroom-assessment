"""
Extracts clean, sentence-structured English text from uploaded classroom teaching materials:
- PPTX (ppt/slides/slide*.xml, preserving paragraph/bullet sentence boundaries)
- DOCX (word/document.xml, or macOS textutil fallback)
- DOC / RTF (macOS textutil when available, with ASCII fallback)
- PDF (BT..ET Tj/TJ stream extraction with FlateDecode, UTF-16BE & noise filtering)
- TXT / MD / CSV
"""

import io
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from typing import List


def _ensure_sentence_end(text: str) -> str:
    t = text.strip()
    if not t:
        return ""
    if t[-1] not in ".!?":
        t += "."
    return t


def _clean_extracted_prose(raw: str) -> str:
    # Fix hyphenated line-breaks from PDFs/docs: "algo-\nrithm" -> "algorithm"
    text = re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])", r"\1\2", raw)
    # Replace multiple newlines with sentence breaks where needed
    lines: List[str] = []
    for line in text.splitlines():
        s = re.sub(r"\s+", " ", line).strip()
        if not s:
            continue
        # Drop PDF/binary junk lines that lack real alphabetic words
        alpha_chars = sum(1 for ch in s if ch.isalpha())
        if len(s) >= 4 and alpha_chars / max(1, len(s)) < 0.45:
            continue
        words = re.findall(r"[A-Za-z]{2,}", s)
        if not words:
            continue
        lines.append(_ensure_sentence_end(s) if len(words) >= 4 else s)
    joined = " ".join(lines)
    return re.sub(r"\s+", " ", joined).strip()


def _extract_docx_text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid DOCX file: missing word/document.xml")
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: List[str] = []
    for para in root.iter():
        if para.tag.endswith("}p"):
            texts = [node.text for node in para.iter() if node.tag.endswith("}t") and node.text]
            joined = "".join(texts).strip()
            if joined:
                paragraphs.append(_ensure_sentence_end(joined))
    if not paragraphs:
        texts = [node.text.strip() for node in root.iter() if node.tag.endswith("}t") and node.text and node.text.strip()]
        if texts:
            paragraphs.append(_ensure_sentence_end(" ".join(texts)))
    return "\n".join(paragraphs)


def _extract_pptx_text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        slide_names = sorted(
            [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.findall(r"\d+", s)[0]),
        )
        if not slide_names:
            raise ValueError("Invalid PPTX file: no slides found")
        paragraphs: List[str] = []
        for sname in slide_names:
            root = ET.fromstring(zf.read(sname))
            slide_paras: List[str] = []
            for para in root.iter():
                if para.tag.endswith("}p"):
                    texts = [node.text for node in para.iter() if node.tag.endswith("}t") and node.text]
                    joined = " ".join(t.strip() for t in texts if t.strip()).strip()
                    if joined:
                        slide_paras.append(_ensure_sentence_end(joined))
            if not slide_paras:
                texts = [node.text.strip() for node in root.iter() if node.tag.endswith("}t") and node.text and node.text.strip()]
                if texts:
                    slide_paras.append(_ensure_sentence_end(" ".join(texts)))
            paragraphs.extend(slide_paras)
    return "\n".join(paragraphs)


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    # Handle PDF octal escapes and backslash escapes
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        b = raw_bytes[i]
        if b == 92 and i + 1 < n:  # backslash
            nxt = raw_bytes[i + 1]
            if 48 <= nxt <= 55:  # octal \ddd
                oct_digits = bytes([nxt])
                j = i + 2
                while j < n and len(oct_digits) < 3 and 48 <= raw_bytes[j] <= 55:
                    oct_digits += bytes([raw_bytes[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
            escape_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in escape_map:
                out.append(escape_map[nxt])
            else:
                out.append(nxt)
            i += 2
            continue
        out.append(b)
        i += 1

    raw_out = bytes(out)
    if raw_out.startswith(b"\xfe\xff"):
        return raw_out[2:].decode("utf-16-be", errors="ignore")
    try:
        return raw_out.decode("utf-8")
    except UnicodeDecodeError:
        return raw_out.decode("latin-1", errors="ignore")


def _extract_pdf_text(content: bytes) -> str:
    lines: List[str] = []
    # Collect both compressed and uncompressed stream payloads
    streams: List[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", content, re.DOTALL):
        raw_stream = match.group(1)
        try:
            streams.append(zlib.decompress(raw_stream))
        except Exception:
            streams.append(raw_stream)

    if not streams:
        streams = [content]

    for stream_bytes in streams:
        # Look for text blocks BT ... ET
        bt_blocks = re.findall(rb"BT\b(.*?)\bET", stream_bytes, re.DOTALL)
        targets = bt_blocks if bt_blocks else [stream_bytes]
        for blk in targets:
            # Split by vertical text movement operators to preserve line breaks
            sublines = re.split(rb"\b(?:T\*|Td|TD|Tm)\b", blk)
            for sub in sublines:
                parts: List[str] = []
                # Match either [...] TJ or (...) Tj / ' / "
                for tok in re.finditer(rb"\[(.*?)\]\s*TJ|\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|'|\"|\b)", sub, re.DOTALL):
                    if tok.group(1) is not None:
                        inner_segs = []
                        for seg in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)|(-?\d+(?:\.\d+)?)", tok.group(1)):
                            if seg.group(1) is not None:
                                inner_segs.append(_decode_pdf_literal(seg.group(1)))
                            elif seg.group(2) is not None:
                                try:
                                    # Large negative kerning values in TJ arrays indicate word spaces
                                    if float(seg.group(2)) <= -140:
                                        inner_segs.append(" ")
                                except Exception:
                                    pass
                        txt = "".join(inner_segs)
                    else:
                        txt = _decode_pdf_literal(tok.group(2) or b"")
                    if txt:
                        parts.append(txt)
                line = "".join(parts).strip()
                if line and sum(1 for c in line if c.isalpha()) >= 2:
                    lines.append(line)

    # Filter PDF structural noise
    filtered = []
    pdf_noise = ("xref", "endobj", "endstream", "FlateDecode", "FontDescriptor", "CIDInit", "Adobe")
    for ln in lines:
        if any(tok in ln for tok in pdf_noise):
            continue
        filtered.append(ln)
    return "\n".join(filtered)


def _try_macos_textutil(suffix: str, content: bytes) -> str:
    if not os.path.exists("/usr/bin/textutil"):
        return ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(content)
            tmp.flush()
            res = subprocess.run(
                ["/usr/bin/textutil", "-convert", "txt", "-stdout", tmp.name],
                capture_output=True,
                timeout=8,
            )
            if res.returncode == 0:
                return res.stdout.decode("utf-8", errors="replace")
    except Exception:
        return ""
    return ""


def _extract_xlsx_text(content: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    lines: List[str] = []
    for sheet in wb.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            continue
        headers = [str(c).strip() if c is not None else "" for c in rows[0]]
        has_headers = any(headers) and len(rows) > 1
        for r_idx, row in enumerate(rows):
            vals = [str(c).strip() if c is not None else "" for c in row]
            if not any(vals):
                continue
            if r_idx == 0 and has_headers:
                continue
            if has_headers:
                pairs = [f"{headers[i]}: {vals[i]}" for i in range(min(len(headers), len(vals))) if headers[i] and vals[i]]
                line = ", ".join(pairs) if pairs else " ".join(v for v in vals if v)
            else:
                line = " ".join(v for v in vals if v)
            if line:
                lines.append(_ensure_sentence_end(line))
    wb.close()
    return "\n".join(lines)


def extract_material_text(filename: str, content: bytes) -> tuple[str, str]:
    lower = (filename or "").lower()
    raw_text = ""
    if lower.endswith(".docx"):
        ftype = "docx"
        try:
            raw_text = _extract_docx_text(content)
        except Exception:
            raw_text = _try_macos_textutil(".docx", content)
    elif lower.endswith(".pptx"):
        ftype = "pptx"
        raw_text = _extract_pptx_text(content)
    elif lower.endswith((".xlsx", ".xlsm")):
        ftype = "xlsx"
        raw_text = _extract_xlsx_text(content)
    elif lower.endswith(".pdf"):
        ftype = "pdf"
        raw_text = _extract_pdf_text(content)
    elif lower.endswith((".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".xml", ".py", ".java", ".c", ".cpp", ".js")):
        ftype = lower.rsplit(".", 1)[-1]
        raw_text = content.decode("utf-8", errors="replace")
    elif lower.endswith((".doc", ".rtf")):
        ftype = lower.rsplit(".", 1)[-1]
        raw_text = _try_macos_textutil(f".{ftype}", content)
        if not raw_text:
            ascii_runs = re.findall(rb"[A-Za-z0-9 ,.;:()'\"\-/%]{10,}", content)
            raw_text = "\n".join(r.decode("latin-1", errors="ignore").strip() for r in ascii_runs)
    elif lower.endswith((".ppt", ".xls")):
        ftype = lower.rsplit(".", 1)[-1]
        ascii_runs = re.findall(rb"[A-Za-z0-9 ,.;:()'\"\-/%]{10,}", content)
        raw_text = "\n".join(r.decode("latin-1", errors="ignore").strip() for r in ascii_runs)
    else:
        # Generic UTF-8 fallback for any other text-based document
        ftype = lower.rsplit(".", 1)[-1] if "." in lower else "txt"
        raw_text = content.decode("utf-8", errors="ignore")

    cleaned = _clean_extracted_prose(raw_text)
    if len(cleaned) < 25 or len(re.findall(r"[A-Za-z]{3,}", cleaned)) < 5:
        raise ValueError(
            "Could not extract enough readable English text from this file (scanned/image-only PDFs cannot be parsed without OCR). Try a text-based PDF, DOCX, PPTX, XLSX, CSV, or paste notes."
        )
    return ftype, cleaned
