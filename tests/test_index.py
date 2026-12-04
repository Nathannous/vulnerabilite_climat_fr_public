"""Tests de l'indice : composition membre par membre + effondrement par quantiles (sans réseau)."""

from __future__ import annotations

import pandas as pd

from index import build as index_build


def _per_member(members_alea: dict[str, list[float]]) -> pd.DataFrame:
    """2 carreaux (a,b) ; `members_alea` = {membre: [alea_a, alea_b]}. Statiques diffusés."""
    rows = []
    static = {"a": (100.0, 0.30), "b": (50.0, 0.10)}  # (population, part_65plus)
    for membre, (alea_a, alea_b) in members_alea.items():
        for cid, alea in (("a", alea_a), ("b", alea_b)):
            pop, p65 = static[cid]
            rows.append(
                {
                    "carreau_id": cid,
                    "membre": membre,
                    "valeur_alea": alea,
                    "population": pop,
                    "part_65plus": p65,
                }
            )
    return pd.DataFrame(rows)


def test_compose_blocs_presents_et_capacite_absente():
    weights = index_build.load_weights()
    per_member = _per_member({"SYNTH01": [20.0, 5.0]})
    mi, blocs = index_build.compute_member_index(per_member, weights)
    # Capacité (part_vegetal) absente en Phase 0 → non composée ; 3 blocs présents.
    assert set(blocs) == {"alea", "exposition", "sensibilite"}
    assert "sous_capacite" not in mi.columns
    assert (mi["indice"] >= 0).all() and (mi["indice"] <= 1).all()
    # Carreau 'a' domine sur les 3 blocs (aléa, pop, âge max) → indice max = a.
    a = mi[mi["carreau_id"] == "a"]["indice"].iloc[0]
    b = mi[mi["carreau_id"] == "b"]["indice"].iloc[0]
    assert a > b


def test_collapse_un_membre_degenere():
    weights = index_build.load_weights()
    mi, blocs = index_build.compute_member_index(_per_member({"SYNTH01": [20.0, 5.0]}), weights)
    res = index_build.collapse_members(mi, blocs)
    r = res.iloc[0]
    # 1 membre → distribution dégénérée : médiane = P10 = P90, accord = 1.
    assert abs(r["indice_median"] - r["indice_p10"]) < 1e-9
    assert abs(r["indice_median"] - r["indice_p90"]) < 1e-9
    assert abs(r["accord_inter_membres"] - 1.0) < 1e-9


def test_collapse_dispersion_reduit_accord():
    weights = index_build.load_weights()
    # 2 membres très dispersés sur l'aléa → P90 > P10 → accord < 1.
    mi, blocs = index_build.compute_member_index(
        _per_member({"SYNTH01": [0.0, 0.0], "SYNTH02": [30.0, 30.0]}), weights
    )
    res = index_build.collapse_members(mi, blocs)
    r = res[res["carreau_id"] == "a"].iloc[0]
    assert r["indice_p90"] > r["indice_p10"]
    assert r["accord_inter_membres"] < 1.0
