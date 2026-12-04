"""Compose l'indice de vulnérabilité **membre par membre** puis effondre l'ensemble.

Sortie : `vulnerabilite_resultat` (table servie, slim, docs/PROJECT.md §12) — `indice_median`,
`indice_p10`, `indice_p90`, `accord_inter_membres` + **sous-indices par bloc** conservés (règle 5),
avec `flag_impute` propagé (règle 6). Deux lectures : niveau (médiane) et robustesse (accord).

Méthode (docs/PROJECT.md §10.1, règles 3–5) :
1. normaliser chaque indicateur en min-max [0,1] ;
2. appliquer le **sens** (`+1` aggrave, `-1` atténue → `1 - norm`) ;
3. composer par bloc (poids `config/weights.yaml`), **renormalisés sur les blocs présents** — en
   Phase 0 la capacité (OCS GE) est absente, on compose sur aléa/exposition/sensibilité ;
4. calculer l'indice **pour chaque membre** (l'aléa varie par membre ; les indicateurs statiques
   sont diffusés) — JAMAIS moyenner l'ensemble avant l'indice ;
5. effondrer par **quantiles DuckDB** (médiane, P10, P90) et mesurer l'accord inter-membres.

`accord_inter_membres = 1 - (P90 - P10)` borné [0,1] (1 = plein accord). Avec 1 membre (Phase 0),
la distribution est dégénérée : médiane = P10 = P90 et accord = 1 (robustesse dégénérée assumée).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd
import yaml

from grid.build import INTERIM_DIR as GRILLE_DIR
from hazard.build import INTERIM_DIR as ALEA_DIR
from zonal.build import INTERIM_DIR as INDICS_DIR

WEIGHTS_PATH = Path("config/weights.yaml")
PROCESSED_DIR = Path("data/processed/vulnerabilite")

# Indicateurs statiques bruts joints à la table servie (exploration multicritère façon Pappers) :
# valeurs lisibles (parts ∈ [0,1]) à côté des sous-indices normalisés. Absents d'un dép → omis.
RAW_INDICS = [
    "part_65plus",
    "part_moins6",
    "taux_pauvrete",
    "part_menages_isoles",
    "part_log_avant45",
    "part_log_collectif",
    "part_grands_menages",
    "part_fam_mono",
    "part_proprietaires",
    "part_log_social",
    "part_log_45_70",
    "part_dpe_fg",
    "part_vegetal",
    "part_impermeable",
    "part_arboree",
    "part_eau",
    "dens_etab_fragile",
    "part_80plus",
    "niveau_vie_moyen",
    "surf_par_personne",
    "part_maisons",
    "recharge_estivale",
]

# Indicateur (nom dans weights.yaml) → colonne de données. `part_vegetal` (capacité) n'est pas
# disponible en Phase 0 : les blocs sans indicateur présent sont ignorés (poids renormalisés).
IND_COLUMN = {
    "jours_forte_chaleur": "valeur_alea",
    "population": "population",
    "part_65plus": "part_65plus",
    "part_moins6": "part_moins6",
    "taux_pauvrete": "taux_pauvrete",
    "part_menages_isoles": "part_menages_isoles",
    "part_log_avant45": "part_log_avant45",
    "part_log_collectif": "part_log_collectif",
    "part_grands_menages": "part_grands_menages",
    "part_fam_mono": "part_fam_mono",
    "part_proprietaires": "part_proprietaires",
    "part_log_social": "part_log_social",
    "part_log_45_70": "part_log_45_70",
    "part_dpe_fg": "part_dpe_fg",
    "part_vegetal": "part_vegetal",
    "part_impermeable": "part_impermeable",
    "part_arboree": "part_arboree",
    "part_eau": "part_eau",
    "dens_etab_fragile": "dens_etab_fragile",
}


def load_weights(weights_path: Path = WEIGHTS_PATH) -> dict:
    return yaml.safe_load(Path(weights_path).read_text())


def _minmax(s: pd.Series) -> pd.Series:
    """Normalisation min-max sur [0,1]. Colonne constante → 0,0 (aucune variation relative)."""
    lo, hi = float(s.min()), float(s.max())
    if hi <= lo:
        return pd.Series(0.0, index=s.index)
    return (s - lo) / (hi - lo)


def compute_member_index(per_member: pd.DataFrame, weights: dict) -> tuple[pd.DataFrame, list[str]]:
    """Indice de vulnérabilité par (carreau, membre) + sous-indices par bloc (fonction pure).

    `per_member` : une ligne par (carreau_id, membre) portant les colonnes indicateurs présentes
    (`valeur_alea` varie par membre ; `population`, `part_65plus` sont diffusées). Retourne le
    DataFrame enrichi (indice + `sous_<bloc>`) et la liste des blocs présents.
    """
    df = per_member.copy()
    blocs_w = weights["blocs"]
    ind_w = weights["indicateurs"]
    sens = weights["sens"]

    present_blocs = []
    bloc_scores = {}
    for bloc, indicateurs in ind_w.items():
        # Indicateurs du bloc effectivement présents dans les données.
        dispo = {name: w for name, w in indicateurs.items() if IND_COLUMN.get(name) in df.columns}
        if not dispo:
            continue
        wsum = sum(dispo.values())
        score = pd.Series(0.0, index=df.index)
        for name, w in dispo.items():
            col = IND_COLUMN[name]
            norm = _minmax(df[col])
            if sens.get(name, 1) < 0:  # indicateur atténuant (capacité) → inversé
                norm = 1.0 - norm
            score = score + (w / wsum) * norm
        bloc_scores[bloc] = score
        df[f"sous_{bloc}"] = score
        present_blocs.append(bloc)

    # Composition globale : poids de bloc renormalisés sur les blocs présents.
    bloc_wsum = sum(blocs_w[b] for b in present_blocs)
    indice = pd.Series(0.0, index=df.index)
    for bloc in present_blocs:
        indice = indice + (blocs_w[bloc] / bloc_wsum) * bloc_scores[bloc]
    df["indice"] = indice
    return df, present_blocs


def collapse_members(member_index: pd.DataFrame, present_blocs: list[str]) -> pd.DataFrame:
    """Effondre l'ensemble par carreau via **quantiles DuckDB** → table servie (fonction pure)."""
    sous_cols = ", ".join(f"quantile_cont(sous_{b}, 0.5) AS sous_indice_{b}" for b in present_blocs)
    con = duckdb.connect()
    con.register("mi", member_index)
    q = f"""
        SELECT
            carreau_id,
            quantile_cont(indice, 0.5) AS indice_median,
            quantile_cont(indice, 0.1) AS indice_p10,
            quantile_cont(indice, 0.9) AS indice_p90,
            greatest(0.0, 1.0 - (quantile_cont(indice, 0.9) - quantile_cont(indice, 0.1)))
                AS accord_inter_membres,
            {sous_cols}
        FROM mi
        GROUP BY carreau_id
    """
    out = con.execute(q).df()
    con.close()
    return out


def _find_alea_dir(dep: str, horizon: float) -> tuple[Path, str]:
    """Localise la partition aléa (alea_membre) pour dep+horizon et en extrait le nom d'aléa."""
    base = ALEA_DIR / f"dep={dep}"
    matches = sorted(base.glob(f"alea=*/horizon={horizon}/alea_membre.parquet"))
    if not matches:
        raise FileNotFoundError(
            f"alea_membre absent pour dep={dep} horizon={horizon} — lancer `make hazard` d'abord"
        )
    path = matches[0]
    alea = path.parent.parent.name.split("=", 1)[1]  # 'alea=chaleur_SYNTH' → 'chaleur_SYNTH'
    return path, alea


def build(
    dep: str = "all",
    horizon: float = 2.7,
    weights_path: Path = WEIGHTS_PATH,
    processed_dir: Path = PROCESSED_DIR,
) -> Path | None:
    """Calcule l'indice par membre puis résume par quantiles et accord. Retourne le chemin écrit."""
    if dep == "all":
        raise NotImplementedError("index.build : dérouler par département (--dep XX).")

    grille = gpd.read_parquet(GRILLE_DIR / f"dep={dep}" / "grille_carreau.parquet")
    indics = pd.read_parquet(INDICS_DIR / f"dep={dep}" / "carreau_indics.parquet")
    alea_path, alea = _find_alea_dir(dep, horizon)
    alea_membre = pd.read_parquet(alea_path)

    # Une ligne par (carreau, membre) : aléa par membre + indicateurs statiques diffusés.
    per_member = alea_membre.merge(indics, on="carreau_id", how="inner")
    weights = load_weights(weights_path)
    member_index, present_blocs = compute_member_index(per_member, weights)
    resultat = collapse_members(member_index, present_blocs)

    # Jointure géométrie + propagation de l'incertitude (flag_impute, pop) → table servie.
    served = grille[["carreau_id", "geometry", "pop", "flag_impute"]].merge(
        resultat, on="carreau_id", how="inner"
    )
    # Valeurs BRUTES pour l'exploration multicritère (au-delà de l'indice normalisé) :
    # aléa brut par carreau = médiane de l'ensemble (jours de chaleur) + indicateurs statiques.
    jours = (
        alea_membre.groupby("carreau_id")["valeur_alea"]
        .median()
        .rename("jours_chaleur")
        .reset_index()
    )
    raw_cols = [c for c in RAW_INDICS if c in indics.columns]
    served = served.merge(jours, on="carreau_id", how="left").merge(
        indics[["carreau_id", *raw_cols]], on="carreau_id", how="left"
    )
    served = gpd.GeoDataFrame(served, geometry="geometry", crs=grille.crs)

    out_dir = processed_dir / f"dep={dep}" / f"alea={alea}" / f"horizon={horizon}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "vulnerabilite_resultat.parquet"
    served.to_parquet(out_path)
    print(
        f"vulnerabilite_resultat dep={dep} alea={alea} horizon={horizon}: "
        f"{len(served)} carreaux, blocs={present_blocs} → {out_path}"
    )
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default="all")
    parser.add_argument("--horizon", type=float, default=2.7)
    args = parser.parse_args()
    build(dep=args.dep, horizon=args.horizon)


if __name__ == "__main__":
    main()
