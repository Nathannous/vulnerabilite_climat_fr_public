"""Tests de `zonal.build.compute_indics` sur micro-fixture (aucun réseau)."""

from __future__ import annotations

import pandas as pd

from zonal import build as zonal_build


def _carreaux():
    return pd.DataFrame(
        {
            "carreau_id": ["a", "b", "c"],
            "ind": [100.0, 0.0, 50.0],  # b : population nulle → part = 0 (pas de division /0)
            "ind_65_79": [20.0, 0.0, 5.0],
            "ind_80p": [10.0, 0.0, 0.0],
            "ind_0_3": [3.0, 0.0, 0.0],
            "ind_4_5": [2.0, 0.0, 0.0],
            "men": [40.0, 0.0, 20.0],  # b : 0 ménage → taux = 0
            "men_pauv": [8.0, 0.0, 0.0],
            "men_1ind": [12.0, 0.0, 0.0],
            "log_av45": [10.0, 0.0, 0.0],
            "log_45_70": [10.0, 0.0, 0.0],
            "log_70_90": [10.0, 0.0, 0.0],
            "log_ap90": [10.0, 0.0, 0.0],
            "log_soc": [8.0, 0.0, 0.0],
            "men_coll": [16.0, 0.0, 0.0],
            "men_5ind": [4.0, 0.0, 0.0],
            "men_fmp": [6.0, 0.0, 0.0],
            "men_prop": [20.0, 0.0, 0.0],
            "ind_snv": [2000000.0, 0.0, 500000.0],
            "men_surf": [3600.0, 0.0, 1800.0],
            "men_mais": [24.0, 0.0, 0.0],
        }
    )


def test_compute_indics_valeurs():
    out = zonal_build.compute_indics(_carreaux())
    assert list(out.columns) == zonal_build.INDICS_COLS
    a = out[out["carreau_id"] == "a"].iloc[0]
    assert a["population"] == 100.0 and abs(a["part_65plus"] - 0.30) < 1e-9
    assert abs(a["part_moins6"] - 0.05) < 1e-9  # (3+2)/100
    assert abs(a["taux_pauvrete"] - 0.20) < 1e-9  # 8/40
    assert abs(a["part_menages_isoles"] - 0.30) < 1e-9  # 12/40
    assert abs(a["part_log_avant45"] - 0.25) < 1e-9  # 10/40
    b = out[out["carreau_id"] == "b"].iloc[0]
    assert b["part_65plus"] == 0.0 and b["taux_pauvrete"] == 0.0  # gardes division par zéro


def test_compute_indics_restriction_referentiel():
    out = zonal_build.compute_indics(_carreaux(), carreau_ids={"a", "c"})
    assert sorted(out["carreau_id"]) == ["a", "c"]
