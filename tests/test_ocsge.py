"""Tests OCS GE : classification couverture (pure) + overlay carreau (micro-fixture)."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Polygon

from ingestion import ocsge
from zonal.build import ocsge_fractions


def test_classe_couverture():
    assert ocsge.classe_couverture("CS1.1.1.1") == "impermeable"  # bâti
    assert ocsge.classe_couverture("CS1.1.1.2") == "impermeable"  # revêtement imperméable
    assert ocsge.classe_couverture("CS2.1.1.1") == "arboree"  # forêt de feuillus (ombre + ET)
    assert ocsge.classe_couverture("CS2.1.1.3") == "arboree"  # peuplement mixte
    assert ocsge.classe_couverture("CS2.1.2") == "vegetal_bas"  # arbustes (ligneux bas)
    assert ocsge.classe_couverture("CS2.2.1") == "vegetal_bas"  # herbacé
    assert ocsge.classe_couverture("CS1.2.2") == "eau"  # surfaces d'eau
    assert ocsge.classe_couverture("CS1.2.1") == "autre"  # minéral perméable
    assert ocsge.classe_couverture("CS2.2.2") == "autre"  # non ligneux non végétal


def test_dep_token():
    assert ocsge._dep_token("09") == "D009"
    assert ocsge._dep_token("31") == "D031"
    assert ocsge._dep_token("2A") == "D02A"


def _carre(x, y, taille=200.0):
    return Polygon([(x, y), (x + taille, y), (x + taille, y + taille), (x, y + taille)])


def test_ocsge_fractions_parts():
    # 1 carreau 200 m (40 000 m²) : arboré sur un quart gauche-haut (100×100 = 0,25), herbacé
    # (vegetal_bas) sur un quart gauche-bas (0,25), imperméable sur un quart bas-droit (0,25),
    # eau sur un quart haut-droit (0,25). part_vegetal = arboré + herbacé = 0,5 (rétrocompatible).
    carreaux = gpd.GeoDataFrame({"carreau_id": ["c"], "geometry": [_carre(0, 0)]}, crs="EPSG:2154")
    couverture = gpd.GeoDataFrame(
        {
            "classe": ["arboree", "vegetal_bas", "impermeable", "eau"],
            "geometry": [
                Polygon([(0, 100), (100, 100), (100, 200), (0, 200)]),
                Polygon([(0, 0), (100, 0), (100, 100), (0, 100)]),
                Polygon([(100, 0), (200, 0), (200, 100), (100, 100)]),
                Polygon([(100, 100), (200, 100), (200, 200), (100, 200)]),
            ],
        },
        crs="EPSG:2154",
    )
    frac = ocsge_fractions(carreaux, couverture).set_index("carreau_id")
    assert abs(frac.loc["c", "part_vegetal"] - 0.5) < 1e-6  # arboré + herbacé
    assert abs(frac.loc["c", "part_arboree"] - 0.25) < 1e-6
    assert abs(frac.loc["c", "part_impermeable"] - 0.25) < 1e-6
    assert abs(frac.loc["c", "part_eau"] - 0.25) < 1e-6
