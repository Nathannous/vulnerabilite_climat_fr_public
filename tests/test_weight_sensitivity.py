"""Tests de l'analyse de sensibilité aux poids (micro-fixture, aucun réseau)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from analysis import weight_sensitivity as ws
from index.build import compute_member_index

WEIGHTS = {
    "blocs": {"alea": 0.5, "sensibilite": 0.3, "capacite": 0.2},
    "indicateurs": {
        "alea": {"jours_forte_chaleur": 1.0},
        "sensibilite": {"part_65plus": 0.6, "taux_pauvrete": 0.4},
        "capacite": {"part_vegetal": 1.0},
    },
    "sens": {
        "jours_forte_chaleur": 1,
        "part_65plus": 1,
        "taux_pauvrete": 1,
        "part_vegetal": -1,
    },
}


def _df():
    return pd.DataFrame(
        {
            "carreau_id": ["a", "b", "c", "d"],
            "valeur_alea": [10.0, 2.0, 6.0, 8.0],
            "part_65plus": [0.4, 0.1, 0.2, 0.3],
            "taux_pauvrete": [0.2, 0.05, 0.3, 0.1],
            "part_vegetal": [0.1, 0.9, 0.5, 0.2],
        }
    )


def test_index_from_matches_pipeline():
    """Le chemin rapide (precompute+index_from) reproduit EXACTEMENT compute_member_index."""
    df = _df()
    ref, _ = compute_member_index(df, WEIGHTS)
    fast = ws.index_from(ws.precompute(df, WEIGHTS), WEIGHTS)
    np.testing.assert_allclose(fast, ref["indice"].to_numpy(), rtol=1e-12, atol=1e-12)


def test_metrics_identite():
    """Indice comparé à lui-même : ρ=1 et Jaccard=1 (décile haut identique)."""
    base = np.array([0.1, 0.9, 0.5, 0.2, 0.7, 0.3])
    base_rank = ws._rank(base)
    top = set(np.argpartition(base, len(base) - 2)[len(base) - 2 :].tolist())
    rho, jac = ws._metrics(base_rank, base.copy(), top)
    assert rho == 1.0 and jac == 1.0


def test_run_structure():
    """`run` renvoie les 4 régimes + le classement d'influence, sur la micro-fixture."""
    res = ws.run(_df(), WEIGHTS, n=5, seed=0)
    assert res["n_carreaux"] == 4
    assert {"bloc_uniform", "bloc_local", "indicateur_mc", "poids_egaux"} <= res.keys()
    assert 0.0 <= res["bloc_uniform"]["rho_med"] <= 1.0
    assert all("indicateur" in r and "rho" in r for r in res["retrait_indicateur"])
