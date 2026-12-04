"""Tests de `grid.build.assign_grille` sur micro-fixture (aucun réseau).

Vérifie le rattachement département (code commune natif + repli spatial), le filtrage au
département cible, et la projection vers le schéma référentiel (`pop`, `flag_impute`).
"""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Polygon

from grid import build as grid_build


def _carre(x: float, y: float, taille: float = 200.0) -> Polygon:
    return Polygon([(x, y), (x + taille, y), (x + taille, y + taille), (x, y + taille)])


def _carreaux():
    # 3 carreaux : deux avec code commune (dép 09 et 31), un sans code commune (repli spatial).
    return gpd.GeoDataFrame(
        {
            "carreau_id": ["c09", "c31", "cvide"],
            "lcog_geo": ["09122", "31555", ""],
            "ind": [30.0, 40.0, 7.0],
            "men": [20.0, 15.0, 3.0],  # cvide : men < 11 → flag_impute
            "geometry": [_carre(0, 0), _carre(10_000, 0), _carre(100, 0)],
        },
        crs="EPSG:2154",
    )


def _dept09_poly():
    # Polygone dép 09 couvrant les carreaux c09 (0,0) et cvide (100,0), pas c31 (10 000,0).
    return gpd.GeoDataFrame(
        {"dep": ["09"], "geometry": [Polygon([(-50, -50), (500, -50), (500, 500), (-50, 500)])]},
        crs="EPSG:2154",
    )


def test_assign_grille_filtre_et_referentiel():
    grille = grid_build.assign_grille(_carreaux(), "09", _dept09_poly())
    # Seuls les carreaux du dép 09 sont conservés : c09 (natif) + cvide (repli spatial).
    assert sorted(grille["carreau_id"]) == ["c09", "cvide"]
    assert set(grille.columns) == set(grid_build.GRILLE_COLS)
    assert (grille["dep"] == "09").all()
    # pop = ind ; flag_impute = men < 11.
    cvide = grille[grille["carreau_id"] == "cvide"].iloc[0]
    assert cvide["pop"] == 7.0 and bool(cvide["flag_impute"]) is True
    c09 = grille[grille["carreau_id"] == "c09"].iloc[0]
    assert bool(c09["flag_impute"]) is False


def test_assign_grille_sans_polygone_ignore_les_vides():
    # Sans polygone de repli, un carreau au code commune vide n'est pas rattaché.
    grille = grid_build.assign_grille(_carreaux(), "09", None)
    assert grille["carreau_id"].tolist() == ["c09"]
