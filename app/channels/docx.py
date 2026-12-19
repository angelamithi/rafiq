"""A small, dependency-free Word (.docx) file for drafts sent on WhatsApp and Telegram.

On chat apps a long message is awkward to copy, so every draft (employer letter, MOHRE
complaint) is also sent as a Word document the worker can open, fill in and share.
The parts she must fill in ([your number], [month]) are highlighted in yellow.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/word/document.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
       '</Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
         'Target="word/document.xml"/></Relationships>')
_FONT = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="24"/>'
_BRACKET = re.compile(r"(\[[^\]]+\])")
_MD = re.compile(r"[*_]{1,2}([^*_]+)[*_]{1,2}")   # chat bold/italic marks -> plain text

MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _run(text: str, *, bold: bool = False, fill: bool = False) -> str:
    props = _FONT + ("<w:b/>" if bold else "") + ('<w:highlight w:val="yellow"/>' if fill else "")
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _para(line: str, *, bold: bool = False) -> str:
    runs = "".join(_run(part, bold=bold, fill=bool(_BRACKET.fullmatch(part)))
                   for part in _BRACKET.split(line) if part)
    return f'<w:p><w:pPr><w:spacing w:after="120"/></w:pPr>{runs}</w:p>'


def build(title: str, body: str) -> bytes:
    """A .docx with the title in bold and one paragraph per line of the draft."""
    lines = [_MD.sub(r"\1", ln) for ln in (body or "").splitlines()]
    paras = _para(title, bold=True) + "".join(_para(ln) for ln in lines)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{paras}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


def filename(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title or "draft").strip("-")[:50] or "draft"
    return f"Rafiq-{slug}.docx"
