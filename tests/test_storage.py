"""Tests du helper storage (routage S3), sans réseau ni backend réel."""

from __future__ import annotations

from ingestion import storage


def test_endpoint_url_ajoute_scheme(monkeypatch):
    # Onyxia fournit l'endpoint sans scheme → boto3 exige https://.
    monkeypatch.setenv("AWS_S3_ENDPOINT", "minio.lab.sspcloud.fr")
    assert storage._endpoint_url() == "https://minio.lab.sspcloud.fr"
    monkeypatch.setenv("AWS_S3_ENDPOINT", "https://deja.avec.scheme")
    assert storage._endpoint_url() == "https://deja.avec.scheme"


def test_parse_url():
    assert storage._parse("s3://nathannoug/vulnclim/raw/x.gpkg") == (
        "nathannoug",
        "vulnclim/raw/x.gpkg",
    )


def test_best_effort_sans_backend(monkeypatch, tmp_path):
    # Ni mc ni AWS → chaque opération est un no-op qui renvoie False (pipeline non bloqué).
    monkeypatch.setattr(storage, "_mc_ready", lambda: False)
    monkeypatch.setattr(storage, "_aws_ready", lambda: False)
    assert storage.available() is False
    assert storage.pull("raw/x", tmp_path / "x") is False
    f = tmp_path / "y"
    f.write_text("data")
    assert storage.push(f, "raw/y") is False
    assert storage.push_to(f, "s3://b/k") is False
    assert storage.mirror_down("raw/d", tmp_path / "d") is False
    assert storage.mirror_up(tmp_path, "interim/d") is False
