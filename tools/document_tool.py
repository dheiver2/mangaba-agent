"""document_convert — turn PDF, Office, HTML and image files into Markdown.

Backends, tried in this order:

1. ``DOCLING_SERVE_URL`` set → POST the file to a docling-serve instance
   (``/v1/convert/file``). This is the production path: one shared,
   on-prem conversion service for every agent.
2. The ``docling`` Python package installed locally (``pip install
   'mangaba-agent[documents]'``) → in-process ``DocumentConverter``.

Either backend gives layout-aware Markdown: reading order, tables as
Markdown tables, and OCR for scanned pages. Nothing leaves the
infrastructure the operator controls.
"""

from __future__ import annotations

import importlib.util
import logging
import os
from pathlib import Path

from tools.registry import registry, tool_error, tool_result

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".md", ".csv",
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp",
    ".epub", ".odt", ".ods", ".odp", ".eml", ".tex",
}

DEFAULT_MAX_CHARS = 60_000
_SERVE_TIMEOUT = float(os.getenv("DOCLING_SERVE_TIMEOUT", "300"))

_local_converter = None


def _serve_url() -> str:
    return os.getenv("DOCLING_SERVE_URL", "").strip().rstrip("/")


def _docling_installed() -> bool:
    return importlib.util.find_spec("docling") is not None


def check_document_requirements() -> bool:
    return bool(_serve_url()) or _docling_installed()


def _convert_via_serve(path: Path, do_ocr: bool) -> str:
    import httpx

    headers = {}
    api_key = os.getenv("DOCLING_SERVE_API_KEY", "").strip()
    if api_key:
        headers["X-Api-Key"] = api_key
    data = {
        "to_formats": "md",
        "do_ocr": "true" if do_ocr else "false",
        "image_export_mode": "placeholder",
    }
    with path.open("rb") as fh:
        resp = httpx.post(
            f"{_serve_url()}/v1/convert/file",
            files={"files": (path.name, fh)},
            data=data,
            headers=headers,
            timeout=_SERVE_TIMEOUT,
        )
    resp.raise_for_status()
    payload = resp.json()
    status = payload.get("status")
    if status not in (None, "success", "partial_success"):
        errors = payload.get("errors") or []
        raise RuntimeError(f"docling-serve status={status}: {errors}")
    md = (payload.get("document") or {}).get("md_content") or ""
    if not md.strip():
        raise RuntimeError("docling-serve returned an empty document")
    return md


def _convert_locally(path: Path, do_ocr: bool) -> str:
    global _local_converter
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    if _local_converter is None or _local_converter[0] != do_ocr:
        opts = PdfPipelineOptions()
        opts.do_ocr = do_ocr
        conv = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
        )
        _local_converter = (do_ocr, conv)
    result = _local_converter[1].convert(str(path))
    md = result.document.export_to_markdown()
    if not md.strip():
        raise RuntimeError("docling produced no text (scanned file without an OCR engine?)")
    return md


def document_convert(path: str, max_chars: int = DEFAULT_MAX_CHARS, do_ocr: bool = True) -> str:
    if not path:
        return tool_error("path is required")
    p = Path(os.path.expanduser(path))
    if not p.is_file():
        return tool_error(f"file not found: {path}")
    ext = p.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return tool_error(
            f"unsupported extension '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    backend = None
    md = None
    errors = []
    if _serve_url():
        try:
            md = _convert_via_serve(p, do_ocr)
            backend = "docling-serve"
        except Exception as exc:  # fall through to local
            logger.warning("docling-serve failed for %s: %s", p.name, exc)
            errors.append(f"docling-serve: {exc}")
    if md is None and _docling_installed():
        try:
            md = _convert_locally(p, do_ocr)
            backend = "docling-local"
        except Exception as exc:
            logger.warning("local docling failed for %s: %s", p.name, exc)
            errors.append(f"docling-local: {exc}")
    if md is None:
        if not errors:
            errors.append("no backend: set DOCLING_SERVE_URL or install the 'documents' extra")
        return tool_error("document conversion failed", details=errors)

    try:
        limit = max(1000, int(max_chars))
    except (TypeError, ValueError):
        limit = DEFAULT_MAX_CHARS
    total = len(md)
    truncated = total > limit
    content = md[:limit]
    if truncated:
        content += f"\n\n[... truncated: {total - limit} more characters. Call again with a larger max_chars if needed.]"
    return tool_result(
        success=True,
        file=p.name,
        backend=backend,
        chars=total,
        truncated=truncated,
        markdown=content,
    )


DOCUMENT_CONVERT_SCHEMA = {
    "name": "document_convert",
    "description": (
        "Convert a document (PDF, DOCX, PPTX, XLSX, HTML, EPUB, ODF or an image) "
        "into clean Markdown, keeping reading order and tables, with OCR for "
        "scanned pages. Use it whenever the user sends or points to a document "
        "you need to read, summarize, extract values from or compare. Prefer it "
        "over read_file or terminal tools such as pdftotext for these formats."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Absolute path to the file (e.g. the path given when the user sent a document).",
            },
            "max_chars": {
                "type": "integer",
                "description": f"Maximum Markdown characters to return (default {DEFAULT_MAX_CHARS}).",
                "default": DEFAULT_MAX_CHARS,
            },
            "do_ocr": {
                "type": "boolean",
                "description": "Run OCR on scanned pages and images (default true). Set false for faster conversion of born-digital PDFs.",
                "default": True,
            },
        },
        "required": ["path"],
    },
}


registry.register(
    name="document_convert",
    toolset="documents",
    schema=DOCUMENT_CONVERT_SCHEMA,
    handler=lambda args, **kw: document_convert(
        path=args.get("path", ""),
        max_chars=args.get("max_chars", DEFAULT_MAX_CHARS),
        do_ocr=args.get("do_ocr", True),
    ),
    check_fn=check_document_requirements,
    emoji="📄",
    max_result_size_chars=200_000,
)
