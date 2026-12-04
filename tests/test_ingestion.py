"""Tests des connecteurs d'ingestion sur micro-fixtures (aucun réseau).

On teste la **logique pure** (normalisation de schéma, transformation GeoJSON→GeoDataFrame) et
la lecture d'un gpkg fixture minuscule — pas les téléchargements (isolés dans des fonctions à part).
"""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Polygon

from ingestion import admin_express, filosofi


def _carre(x: float, y: float, taille: float = 200.0) -> Polygon:
    return Polygon([(x, y), (x + taille, y), (x + taille, y + taille), (x, y + taille)])


def test_filosofi_normalize_casse_et_colonnes():
    # Colonnes en casse source variée + tranche d'âge manquante (ind_80p absente).
    gdf = gpd.GeoDataFrame(
        {
            "Idcar_200m": ["CRS200mN1E1", "CRS200mN1E2"],
            "lcog_geo": ["09122", "31555"],
            "Ind": [12.0, 4.0],
            "Men": [5.0, 2.0],
            "Ind_65_79": [3.0, 1.0],
            "geometry": [_carre(0, 0), _carre(200, 0)],
        },
        crs="EPSG:2154",
    )
    out = filosofi._normalize(gdf)
    assert set(["carreau_id", "lcog_geo", "ind", "men", "ind_65_79", "ind_80p"]).issubset(
        out.columns
    )
    assert out["carreau_id"].tolist() == ["CRS200mN1E1", "CRS200mN1E2"]
    assert (out["ind_80p"] == 0.0).all()  # colonne absente → remplie à 0


def test_filosofi_read_carreaux_gpkg(tmp_path):
    src = gpd.GeoDataFrame(
        {
            "idcar_200m": ["A", "B"],
            "lcog_geo": ["09001", "09002"],
            "ind": [10.0, 20.0],
            "men": [4.0, 15.0],
            "ind_65_79": [2.0, 5.0],
            "ind_80p": [1.0, 2.0],
            "geometry": [_carre(0, 0), _carre(200, 0)],
        },
        crs="EPSG:2154",
    )
    path = tmp_path / "mini.gpkg"
    src.to_file(path, driver="GPKG")
    out = filosofi.read_carreaux(gpkg_path=path)
    assert len(out) == 2
    assert "carreau_id" in out.columns and out.crs.to_epsg() == 2154


def test_admin_express_to_gdf():
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"code_insee": "09", "nom_officiel": "Ariège"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1000, 0], [1000, 1000], [0, 1000], [0, 0]]],
                },
            }
        ],
    }
    gdf = admin_express._to_gdf(geojson)
    assert gdf.loc[0, "dep"] == "09"
    assert gdf.loc[0, "nom"] == "Ariège"
    assert gdf.crs.to_epsg() == 2154
