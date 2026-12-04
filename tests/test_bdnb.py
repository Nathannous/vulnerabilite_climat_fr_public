"""Tests BDNB : URL départementale + agrégation DPE F/G au carreau (micro-fixture, sans réseau)."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Point, Polygon

from ingestion import bdnb


def test_download_url():
    url = bdnb.download_url("09")
    assert url.endswith("open_data_millesime_2026-02-a_dep09_gpkg.zip")
    assert "millesime_2026-02-a_dep09" in url
    # Corse en minuscules côté BDNB (dep2a/dep2b), pas dep2A.
    assert bdnb.download_url("2A").endswith("dep2a_gpkg.zip")


def test_dpe_fraction():
    # 1 carreau 200 m avec 2 bâtiments : b1 (4 F/G sur 10), b2 (0 F/G sur 10) → 4/20 = 0,2.
    # Un 3e bâtiment hors carreau ne compte pas.
    carreaux = gpd.GeoDataFrame(
        {"carreau_id": ["c"], "geometry": [Polygon([(0, 0), (200, 0), (200, 200), (0, 200)])]},
        crs="EPSG:2154",
    )
    batiments = gpd.GeoDataFrame(
        {
            "nb_dpe_total": [10, 10, 100],
            "nb_dpe_fg": [4, 0, 100],
            "geometry": [Point(50, 50), Point(150, 150), Point(1000, 1000)],
        },
        crs="EPSG:2154",
    )
    frac = bdnb.dpe_fraction(carreaux, batiments).set_index("carreau_id")
    assert abs(frac.loc["c", "part_dpe_fg"] - 0.2) < 1e-9
    assert "c" in frac.index and len(frac) == 1  # le bâtiment hors carreau est ignoré
