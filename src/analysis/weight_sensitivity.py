"""Analyse de sensibilité aux pondérations de l'indice (docs/PROJECT.md §10.1, règle 7).

Question : **le classement des carreaux les plus vulnérables change-t-il beaucoup si l'on modifie
les poids ?** Un indice robuste aux poids est actionnable ; un indice qui bascule au moindre poids
est une fausse précision.

Méthode : on réutilise la vraie composition (`index.build.compute_member_index`) avec des jeux de
poids **perturbés**, sur la donnée servie nationale (normalisation min-max **nationale** ici, pour
un classement unique et comparable — distinct du servi normalisé par département, choix assumé).
On mesure, vs la pondération de référence (`config/weights.yaml`) :
- **ρ de Spearman** entre indices (1 = classement identique) ;
- **Jaccard du décile haut** : part des 10 % carreaux les plus vulnérables communs (stabilité de la
  cible d'action).

Quatre régimes : poids de **bloc** (Monte-Carlo simplexe + local), poids **intra-bloc**
(Monte-Carlo), **retrait d'un indicateur** (one-at-a-time → influence), et **poids égaux**.
"""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path

import numpy as np
import pandas as pd

from index.build import IND_COLUMN, PROCESSED_DIR, _minmax, load_weights

TOP_FRAC = 0.10  # décile haut = cible d'action (les 10 % les plus vulnérables)


def load_national(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    """Concatène la donnée servie (sans géométrie), alias colonnes pour `compute_member_index`."""
    import pyarrow.parquet as pq

    parts = sorted(
        Path(processed_dir).glob("dep=*/alea=*/horizon=*/vulnerabilite_resultat.parquet")
    )
    ind_cols = [c for c in IND_COLUMN.values() if c.startswith("part_") or c == "dens_etab_fragile"]
    want = ["carreau_id", "jours_chaleur", "pop", *ind_cols]
    frames = []
    for p in parts:
        if "SYNTH" in str(p):
            continue
        avail = set(pq.ParquetFile(p).schema.names)
        frames.append(pd.read_parquet(p, columns=[c for c in want if c in avail]))
    df = pd.concat(frames, ignore_index=True).reindex(columns=want)
    df = df.rename(columns={"jours_chaleur": "valeur_alea", "pop": "population"})
    # Indicateur absent d'un dép → 0 (l'indice compose sans, cohérent pipeline).
    ind_cols = [c for c in df.columns if c != "carreau_id"]
    df[ind_cols] = df[ind_cols].fillna(0.0)
    return df


def precompute(df: pd.DataFrame, weights: dict) -> dict[str, np.ndarray]:
    """Contribution normée+sensée par indicateur présent (indépendante des poids, calculée 1×).

    Réplique exactement la logique de `index.build.compute_member_index` (min-max puis `1-norm` si
    sens<0) mais **hors des poids**, pour rejouer des milliers de pondérations sans recopier la
    donnée ni renormaliser à chaque fois.
    """
    sens = weights["sens"]
    contribs: dict[str, np.ndarray] = {}
    for inds in weights["indicateurs"].values():
        for name in inds:
            col = IND_COLUMN.get(name)
            if col not in df.columns:
                continue
            norm = _minmax(df[col]).to_numpy()
            if sens.get(name, 1) < 0:  # atténuant (capacité) → inversé
                norm = 1.0 - norm
            contribs[name] = norm
    return contribs


def index_from(contribs: dict[str, np.ndarray], weights: dict) -> np.ndarray:
    """Indice global depuis les contributions précalculées + des poids (blocs renormalisés)."""
    ind_w, bloc_w = weights["indicateurs"], weights["blocs"]
    n = len(next(iter(contribs.values())))
    present, scores = [], {}
    for bloc, inds in ind_w.items():
        dispo = {k: v for k, v in inds.items() if k in contribs}
        if not dispo:
            continue
        wsum = sum(dispo.values())
        score = np.zeros(n)
        for name, w in dispo.items():
            score += (w / wsum) * contribs[name]
        scores[bloc] = score
        present.append(bloc)
    bwsum = sum(bloc_w[b] for b in present)
    idx = np.zeros(n)
    for bloc in present:
        idx += (bloc_w[bloc] / bwsum) * scores[bloc]
    return idx


def _rank(a: np.ndarray) -> np.ndarray:
    """Rangs [0..n-1] (Spearman = Pearson sur les rangs ; évite la dépendance scipy)."""
    r = np.empty(len(a), dtype=np.int64)
    r[a.argsort()] = np.arange(len(a))
    return r


def _metrics(base_rank: np.ndarray, pert: np.ndarray, base_top: set[int]) -> tuple[float, float]:
    """ρ de Spearman + Jaccard du décile haut entre l'indice de référence et l'indice perturbé."""
    rho = float(np.corrcoef(base_rank, _rank(pert))[0, 1])
    k = len(pert) - len(base_top)
    pert_top = set(np.argpartition(pert, k)[k:].tolist())
    jac = len(base_top & pert_top) / len(base_top | pert_top)
    return rho, jac


def _dir_local(rng: np.random.Generator, base: dict, conc: float) -> dict:
    """Poids échantillonnés autour de la référence (Dirichlet concentré)."""
    keys = list(base)
    a = np.array([base[k] for k in keys], dtype=float)
    a = a / a.sum() * conc
    return dict(zip(keys, rng.dirichlet(a), strict=False))


def _dir_uniform(rng: np.random.Generator, keys: list[str]) -> dict:
    """Poids uniformes sur le simplexe (agnostique : n'importe quelle pondération plausible)."""
    return dict(zip(keys, rng.dirichlet(np.ones(len(keys))), strict=False))


def run(df: pd.DataFrame, weights: dict, n: int = 300, seed: int = 42) -> dict:
    """Lance les 4 régimes de perturbation. Retourne un dict de résultats sérialisable."""
    rng = np.random.default_rng(seed)
    contribs = precompute(df, weights)
    base = index_from(contribs, weights)
    base_rank = _rank(base)
    k = int(len(base) * (1 - TOP_FRAC))
    base_top = set(np.argpartition(base, k)[k:].tolist())

    def summ(pairs):
        rhos = np.array([r for r, _ in pairs])
        jacs = np.array([j for _, j in pairs])
        return {
            "rho_min": float(rhos.min()),
            "rho_med": float(np.median(rhos)),
            "rho_p05": float(np.quantile(rhos, 0.05)),
            "jac_min": float(jacs.min()),
            "jac_med": float(np.median(jacs)),
            "jac_p05": float(np.quantile(jacs, 0.05)),
            "n": len(pairs),
        }

    # 1) poids de BLOC — simplexe uniforme (stress large) + local (±autour de la référence).
    bloc_keys = list(weights["blocs"])
    mc_bloc_unif, mc_bloc_loc = [], []
    for _ in range(n):
        w = deepcopy(weights)
        w["blocs"] = _dir_uniform(rng, bloc_keys)
        mc_bloc_unif.append(_metrics(base_rank, index_from(contribs, w), base_top))
        w = deepcopy(weights)
        w["blocs"] = _dir_local(rng, weights["blocs"], conc=40)
        mc_bloc_loc.append(_metrics(base_rank, index_from(contribs, w), base_top))

    # 2) poids INTRA-BLOC — simplexe uniforme par bloc (agnostique sur l'importance de chaque ind.).
    mc_ind = []
    for _ in range(n):
        w = deepcopy(weights)
        for bloc, inds in weights["indicateurs"].items():
            w["indicateurs"][bloc] = _dir_uniform(rng, list(inds))
        mc_ind.append(_metrics(base_rank, index_from(contribs, w), base_top))

    # 3) RETRAIT d'un indicateur (poids → 0) : influence de chacun sur le classement.
    oat = []
    for bloc, inds in weights["indicateurs"].items():
        for name in inds:
            if IND_COLUMN.get(name) not in df.columns:
                continue
            w = deepcopy(weights)
            w["indicateurs"][bloc] = {k: v for k, v in inds.items() if k != name}
            if not w["indicateurs"][bloc]:  # ne pas vider un bloc entier
                continue
            rho, jac = _metrics(base_rank, index_from(contribs, w), base_top)
            oat.append({"indicateur": name, "bloc": bloc, "rho": rho, "jac_decile": jac})
    oat.sort(key=lambda r: r["rho"])  # plus bas ρ = plus influent

    # 4) POIDS ÉGAUX (blocs égaux + indicateurs égaux dans chaque bloc).
    w = deepcopy(weights)
    w["blocs"] = {b: 1.0 for b in weights["blocs"]}
    for bloc, inds in weights["indicateurs"].items():
        w["indicateurs"][bloc] = {k: 1.0 for k in inds}
    eq_rho, eq_jac = _metrics(base_rank, index_from(contribs, w), base_top)

    return {
        "n_carreaux": int(len(base)),
        "top_frac": TOP_FRAC,
        "bloc_uniform": summ(mc_bloc_unif),
        "bloc_local": summ(mc_bloc_loc),
        "indicateur_mc": summ(mc_ind),
        "poids_egaux": {"rho": eq_rho, "jac_decile": eq_jac},
        "retrait_indicateur": oat,
    }


def _report(res: dict) -> str:
    lines = [
        f"# Sensibilité aux poids — {res['n_carreaux']:,} carreaux".replace(",", " "),
        "",
        f"Décile haut = les {int(res['top_frac'] * 100)} % les plus vulnérables (cible d'action).",
        "ρ = Spearman (1 = classement identique) · Jaccard = part du décile haut conservée.",
        "",
        "| Perturbation | ρ médian | ρ pire (P05/min) | Jaccard décile médian | Jaccard pire |",
        "|---|---|---|---|---|",
    ]
    for key, lab in [
        ("bloc_uniform", "Poids de bloc — n'importe lesquels"),
        ("bloc_local", "Poids de bloc — ±autour de la réf."),
        ("indicateur_mc", "Poids intra-bloc — n'importe lesquels"),
    ]:
        s = res[key]
        lines.append(
            f"| {lab} | {s['rho_med']:.3f} | {s['rho_p05']:.3f} | "
            f"{s['jac_med']:.2f} | {s['jac_min']:.2f} |"
        )
    e = res["poids_egaux"]
    lines.append(f"| Poids ÉGAUX (vs réf.) | {e['rho']:.3f} | — | {e['jac_decile']:.2f} | — |")
    lines += ["", "## Indicateurs les plus influents (retrait → plus bas ρ)", ""]
    for r in res["retrait_indicateur"][:6]:
        lines.append(
            f"- **{r['indicateur']}** ({r['bloc']}) : "
            f"ρ={r['rho']:.3f}, Jaccard décile={r['jac_decile']:.2f}"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-n", type=int, default=300, help="tirages Monte-Carlo par régime")
    ap.add_argument("--json", type=Path, default=None, help="écrit les résultats en JSON")
    args = ap.parse_args()
    df = load_national()
    res = run(df, load_weights(), n=args.n)
    print(_report(res))
    if args.json:
        args.json.write_text(json.dumps(res, indent=2))
        print(f"\n→ {args.json}")


if __name__ == "__main__":
    main()
