"""Test de la jointure recharge nappes → carreau (fonction pure, aucun réseau)."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Polygon

from zonal.build import recharge_par_carreau


def _carre(x, y, t=200.0):
    return Polygon([(x, y), (x + t, y), (x + t, y + t), (x, y + t)])


def test_recharge_par_carreau():
    # 2 carreaux : 'a' dans une MESO à -0,2 ; 'b' hors de toute MESO (absent du résultat).
    carreaux = gpd.GeoDataFrame(
        {"carreau_id": ["a", "b"], "geometry": [_carre(0, 0), _carre(1000, 1000)]},
        crs="EPSG:2154",
    )
    meso = gpd.GeoDataFrame(
        {"recharge_med": [-0.2], "geometry": [_carre(-100, -100, 400)]},
        crs="EPSG:2154",
    )
    out = recharge_par_carreau(carreaux, meso).set_index("carreau_id")
    assert abs(out.loc["a", "recharge_estivale"] - (-0.2)) < 1e-9
    assert "b" not in out.index  # hors aquifère → absent (NaN chez l'appelant)
