import json

from app import export_openapi


def test_export_is_stable_utf8_with_trailing_newline(tmp_path):
    first = export_openapi.export_openapi(tmp_path / "a.json")
    second = export_openapi.export_openapi(tmp_path / "b.json")
    data = first.read_bytes()
    assert data == second.read_bytes()
    assert data.endswith(b"}\n")
    assert "/v1/regions" in json.loads(data.decode("utf-8"))["paths"]


def test_default_output_is_repo_docs():
    out = export_openapi.DEFAULT_OUTPUT
    assert out.name == "openapi.json"
    assert out.parent.name == "docs"
    assert (out.parent.parent / "backend").is_dir()


def test_export_works_without_aws_config(monkeypatch, tmp_path):
    from core.config import reset_settings

    monkeypatch.delenv("EMBER_ENV")
    monkeypatch.delenv("AWS_REGION")
    monkeypatch.delenv("AWS_DEFAULT_REGION")
    reset_settings()
    assert export_openapi.export_openapi(tmp_path / "c.json").exists()
