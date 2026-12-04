"""Tests du connecteur DRIAS sur fixture texte (aucun réseau, aucun dépôt réel requis)."""

from __future__ import annotations

import pytest

from ingestion import drias

HEADER = (
    "#-----------------------------------------\n"
    "# Experience : {exp}\n"
    "# Modele     : {modele}\n"
    "# Format des enregistrements\n"
    "# Point;Latitude;Longitude;Niveau;NORTXm_seas_JJA;NORTX35D_yr;NORTX30D_yr;NORTR_yr;\n"
    "#-----------------------------------------\n"
)
LIGNES = "139;41.3;9.1;GWL20;30.0;6.2;56.5;74.5;\n999;42.9;1.6;GWL20;33.0;9.9;60.0;80.0;\n"


def _fixture(path, exp="TRACC2023", modele="ALADIN63_CNRM-CM5"):
    path.write_text(HEADER.format(exp=exp, modele=modele) + LIGNES)
    return path


def test_parse_header(tmp_path):
    f = _fixture(tmp_path / "d.txt")
    h = drias.parse_header(f)
    assert h["experience"] == "TRACC2023"
    assert h["modele"] == "ALADIN63_CNRM-CM5"
    assert "NORTX35D_yr" in h["columns"] and h["columns"][0] == "Point"


def test_read_points_indicateur(tmp_path):
    f = _fixture(tmp_path / "d.txt")
    pts = drias.read_points(f, indicateur="NORTX35D_yr", niveau="GWL20")
    assert list(pts.columns) == ["point", "lat", "lon", "valeur"]
    assert pts["valeur"].tolist() == [6.2, 9.9]
    assert pts["lat"].tolist() == [41.3, 42.9]


def test_read_points_niveau_absent_leve(tmp_path):
    f = _fixture(tmp_path / "d.txt")
    with pytest.raises(ValueError):
        drias.read_points(f, indicateur="NORTX35D_yr", niveau="GWL30")


def test_validate_drop_ok(tmp_path):
    _fixture(tmp_path / "membre1.txt")
    meta = drias.validate_drop(tmp_path)
    assert meta["millesime"] == "TRACC2023"
    assert meta["n_membres"] == 1 and meta["complet_17"] is False
    assert meta["membres"] == ["ALADIN63_CNRM-CM5"]


def test_validate_drop_millesime_invalide(tmp_path):
    _fixture(tmp_path / "mauvais.txt", exp="AUTRE-EXP")
    with pytest.raises(ValueError, match="Millésime"):
        drias.validate_drop(tmp_path)


def test_validate_drop_vide(tmp_path, monkeypatch):
    # Neutralise le rapatriement S3 (mc peut être présent dans l'env) → dépôt réellement vide.
    monkeypatch.setattr(drias.storage, "mirror_down", lambda *a, **k: False)
    with pytest.raises(FileNotFoundError):
        drias.validate_drop(tmp_path)
