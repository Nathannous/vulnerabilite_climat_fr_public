"""Tests agrégation LOD : moyenne pondérée population, mapping régions, recomposition d'indice."""

from __future__ import annotations

import pandas as pd

from aggregate import build


def test_weighted_aggregate_pondere_par_pop():
    df = pd.DataFrame(
        {
            "grp": ["a", "a", "b"],
            "pop": [10.0, 30.0, 0.0],
            "jours_chaleur": [2.0, 6.0, 5.0],
            "part_65plus": [0.1, 0.3, 0.9],
            "part_dpe_fg": [0.0, 0.0, 0.0],
            "part_vegetal": [0.0, 0.0, 0.0],
            "part_impermeable": [0.0, 0.0, 0.0],
        }
    )
    agg = build.weighted_aggregate(df, "grp", value_cols=["jours_chaleur", "part_65plus"])
    out = agg.set_index("grp")
    # a : (2·10 + 6·30)/40 = 5 ; 65+ : (0.1·10 + 0.3·30)/40 = 0.25 ; pop = 40
    assert abs(out.loc["a", "jours_chaleur"] - 5.0) < 1e-9
    assert abs(out.loc["a", "part_65plus"] - 0.25) < 1e-9
    assert out.loc["a", "pop"] == 40
    # b : population nulle → indicateurs NaN (pas de fausse valeur)
    assert out.loc["b", "pop"] == 0
    assert pd.isna(out.loc["b", "jours_chaleur"])


def test_load_regions_mapping():
    dep2code, code2nom = build.load_regions()
    assert dep2code["09"] == "76" and code2nom["76"] == "Occitanie"
    assert dep2code["2A"] == "94" and dep2code["75"] == "11"
    # couverture : 96 départements métropole + Corse
    assert len(dep2code) == 96


def test_recompose_index_indicatif():
    weights = build.load_weights()
    agg = pd.DataFrame(
        {
            "code": ["x", "y"],
            "pop": [100.0, 200.0],
            "jours_chaleur": [1.0, 9.0],
            "part_65plus": [0.1, 0.5],
            "part_dpe_fg": [0.0, 0.4],
            "part_vegetal": [0.9, 0.1],
            "part_impermeable": [0.1, 0.9],
        }
    )
    out = build.recompose_index(agg, weights).set_index("code")
    assert "indice_median" in out.columns and out["indice_median"].between(0, 1).all()
    # y (chaud · âgé · passoires · imperméable) plus vulnérable que x
    assert out.loc["y", "indice_median"] > out.loc["x", "indice_median"]
