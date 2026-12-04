import json

import pytest

from tools import document_tool as dt


@pytest.fixture(autouse=True)
def _no_backends(monkeypatch):
    monkeypatch.delenv("DOCLING_SERVE_URL", raising=False)
    monkeypatch.setattr(dt, "_docling_installed", lambda: False)


def _pdf(tmp_path):
    f = tmp_path / "nota.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    return f


def test_requirements_false_without_backend():
    assert dt.check_document_requirements() is False


def test_requirements_true_with_serve(monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling:5001/")
    assert dt.check_document_requirements() is True
    assert dt._serve_url() == "http://docling:5001"


def test_missing_file():
    out = json.loads(dt.document_convert("/nao/existe.pdf"))
    assert "not found" in out["error"]


def test_unsupported_extension(tmp_path):
    f = tmp_path / "x.exe"
    f.write_bytes(b"x")
    out = json.loads(dt.document_convert(str(f)))
    assert "unsupported" in out["error"]


def test_no_backend_error(tmp_path):
    out = json.loads(dt.document_convert(str(_pdf(tmp_path))))
    assert out["error"] == "document conversion failed"


def test_serve_backend_and_truncation(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling:5001")
    monkeypatch.setattr(dt, "_convert_via_serve", lambda p, ocr: "# Título\n" + "a" * 5000)
    out = json.loads(dt.document_convert(str(_pdf(tmp_path)), max_chars=1000))
    assert out["success"] is True
    assert out["backend"] == "docling-serve"
    assert out["truncated"] is True
    assert out["markdown"].startswith("# Título")
    assert "truncated" in out["markdown"]


def test_serve_failure_falls_back_to_local(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling:5001")

    def boom(p, ocr):
        raise RuntimeError("down")

    monkeypatch.setattr(dt, "_convert_via_serve", boom)
    monkeypatch.setattr(dt, "_docling_installed", lambda: True)
    monkeypatch.setattr(dt, "_convert_locally", lambda p, ocr: "| a | b |")
    out = json.loads(dt.document_convert(str(_pdf(tmp_path))))
    assert out["backend"] == "docling-local"
    assert out["markdown"] == "| a | b |"


def test_serve_request_shape(tmp_path, monkeypatch):
    import httpx

    seen = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"status": "success", "document": {"md_content": "ok"}}

    def fake_post(url, files, data, headers, timeout):
        seen.update(url=url, data=data, headers=headers, name=files["files"][0])
        return Resp()

    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling:5001")
    monkeypatch.setenv("DOCLING_SERVE_API_KEY", "k")
    monkeypatch.setattr(httpx, "post", fake_post)
    assert dt._convert_via_serve(_pdf(tmp_path), True) == "ok"
    assert seen["url"] == "http://docling:5001/v1/convert/file"
    assert seen["data"]["to_formats"] == "md"
    assert seen["headers"] == {"X-Api-Key": "k"}
    assert seen["name"] == "nota.pdf"


def test_registered_in_core_and_documents_toolset():
    from mangaba_agent.toolsets import TOOLSETS, _MANGABA_CORE_TOOLS

    assert "document_convert" in _MANGABA_CORE_TOOLS
    assert TOOLSETS["documents"]["tools"] == ["document_convert"]
