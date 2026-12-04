"""Tests du loader PostGIS (parties pures, sans base : la stack se vérifie via compose)."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Point

from serve import postgis


def test_prepare_frame_renomme_geom_reprojette_ajoute_dep():
    gdf = gpd.GeoDataFrame(
        {
            "carreau_id": ["a"],
            "pop": [5.0],
            "indice_median": [0.3],
            "part_65plus": [0.2],
            "geometry": [Point(700000, 6600000)],  # Lambert-93
        },
        crs="EPSG:2154",
    )
    out = postgis.prepare_frame(gdf, "09")
    assert out.geometry.name == "geom"  # renommée pour matcher sql/ddl.sql
    assert out.crs.to_epsg() == 4326  # reprojetée WGS84
    assert (out["dep"] == "09").all()  # clé de partition / idempotence
    # seules les colonnes servies connues sont conservées (+ dep + geom)
    assert set(out.columns) == {"carreau_id", "pop", "indice_median", "part_65plus", "dep", "geom"}


def test_served_paths_prefere_le_reel(tmp_path):
    for alea in ("chaleur_SYNTH", "chaleur"):
        d = tmp_path / "dep=09" / f"alea={alea}" / "horizon=2.7"
        d.mkdir(parents=True)
        (d / "vulnerabilite_resultat.parquet").write_bytes(b"")
    got = postgis._served_paths("09", vuln_dir=tmp_path)
    assert len(got) == 1 and "SYNTH" not in got[0].parent.parent.name


def test_get_engine_url_depuis_libpq(monkeypatch):
    for k, v in {
        "PGHOST": "h",
        "PGPORT": "5433",
        "PGUSER": "u",
        "PGPASSWORD": "p",
        "PGDATABASE": "d",
    }.items():
        monkeypatch.setenv(k, v)
    url = postgis.get_engine().url
    assert (url.host, url.port, url.username, url.database) == ("h", 5433, "u", "d")
    assert url.drivername == "postgresql+psycopg"
