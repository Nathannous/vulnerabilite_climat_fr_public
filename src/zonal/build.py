"""Construit `carreau_indics` : indicateurs statiques agrégés au carreau (sans dimension membre).

Phase 0 — indicateurs **natifs Filosofi** (docs/PROJECT.md §6–7) :
- `population` (exposition) = nombre d'individus du carreau ;
- `part_65plus` (sensibilité) = part des 65 ans et plus.

NB méthode : le carroyé Filosofi 2019 ne fournit pas de coupure « 75+ » native (bornes de tranches
`65_79` / `80p`). L'indicateur de sensibilité aux personnes âgées est donc pris à **65+**, borne
native la plus proche — choix documenté ici et reflété dans `config/weights.yaml`.

Table statique (indépendante de l'ensemble climatique) → GeoParquet-less Parquet partitionné
`dep=XX/`. La géométrie vit dans le référentiel `grille_carreau` (jointure par `carreau_id`).
Étape idempotente et rejouable par département. Autres blocs (BDNB, OCS GE…) : couches suivantes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd

from grid.build import INTERIM_DIR as GRILLE_DIR
from ingestion import admin_express, bdnb, driaseau, filosofi, finess, ocsge

INTERIM_DIR = Path("data/interim/indics")
INDICS_COLS = [
    "carreau_id",
    "population",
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
    "part_80plus",
    "niveau_vie_moyen",
    "surf_par_personne",
    "part_maisons",
]
CARREAU_AIRE_M2 = 200.0 * 200.0  # carreau INSEE 200 m = 40 000 m²


def compute_indics(carreaux: pd.DataFrame, carreau_ids: set[str] | None = None) -> pd.DataFrame:
    """Calcule les indicateurs statiques natifs Filosofi au carreau (fonction pure, testable).

    `carreaux` porte les champs Filosofi normalisés (population, tranches d'âge, ménages, âge du
    bâti). `carreau_ids` restreint au référentiel du département. Chaque part est définie à 0 quand
    son dénominateur est nul (évite la division par zéro).
    """
    df = pd.DataFrame(carreaux).copy()
    if carreau_ids is not None:
        df = df[df["carreau_id"].isin(carreau_ids)]

    def part(num, den):
        return (num.astype(float) / den.astype(float).where(den > 0)).fillna(0.0).to_numpy()

    ind = df["ind"].astype(float)
    men = df["men"].astype(float)
    log_tot = (
        df["log_av45"].astype(float)
        + df["log_45_70"].astype(float)
        + df["log_70_90"].astype(float)
        + df["log_ap90"].astype(float)
    )
    out = pd.DataFrame(
        {
            "carreau_id": df["carreau_id"].to_numpy(),
            "population": ind.to_numpy(),
            # Âge : personnes vulnérables à la chaleur (extrêmes de la pyramide).
            "part_65plus": part(df["ind_65_79"] + df["ind_80p"], ind),
            "part_moins6": part(df["ind_0_3"] + df["ind_4_5"], ind),
            # Social : précarité (moindre accès clim/soins) et isolement (surmortalité canicule).
            "taux_pauvrete": part(df["men_pauv"], men),
            "part_menages_isoles": part(df["men_1ind"], men),
            # Logement : bâti ancien (avant 1945) = mauvaise isolation → surchauffe estivale.
            "part_log_avant45": part(df["log_av45"], log_tot),
            "part_log_45_70": part(df["log_45_70"], log_tot),  # béton non isolé (avant RT 1974)
            "part_log_social": part(df["log_soc"], log_tot),  # parc social précaire + mal isolé
            # Structure du ménage (sensibilité) et statut d'occupation (capacité, propriétaires).
            "part_log_collectif": part(df["men_coll"], men),  # appartements → surchauffe urbaine
            "part_grands_menages": part(df["men_5ind"], men),  # surpeuplement
            "part_fam_mono": part(df["men_fmp"], men),  # familles monoparentales
            "part_proprietaires": part(df["men_prop"], men),  # capacité d'investir (sens -1)
            # Couches d'exploration (hors indice) : grand âge, niveau de vie, occupation, habitat.
            "part_80plus": part(df["ind_80p"], ind),  # 80+ : cœur de la surmortalité canicule
            "niveau_vie_moyen": part(
                df["ind_snv"], ind
            ),  # € /an par personne (gradation précarité)
            "surf_par_personne": part(df["men_surf"], ind),  # m² /pers (faible → sur-occupation)
            "part_maisons": part(df["men_mais"], men),  # maisons individuelles vs collectif
        }
    )
    return out[INDICS_COLS].reset_index(drop=True)


def ocsge_fractions(carreaux: gpd.GeoDataFrame, couverture: gpd.GeoDataFrame) -> pd.DataFrame:
    """Parts de surface OCS GE par carreau (overlay OCS GE, fonction pure).

    Intersecte les carreaux (200 m) avec la couverture OCS GE classée (classes fines), somme les
    aires par classe et rapporte à l'aire du carreau (40 000 m²). Retourne `[carreau_id,
    part_vegetal, part_impermeable, part_arboree, part_eau]` :
    - `part_vegetal`    = arboré + végétation basse (rétrocompatible : CS2.1.* ∪ CS2.2.1) ;
    - `part_arboree`    ⊂ `part_vegetal` (peuplements arborés CS2.1.1.* : ombre + ET) ;
    - `part_impermeable`= CS1.1.* ; `part_eau` = CS1.2.2 (plans/cours d'eau = fraîcheur locale).
    Un carreau sans couverture d'une classe a une part de 0.
    """
    inter = gpd.overlay(
        carreaux[["carreau_id", "geometry"]],
        couverture[["classe", "geometry"]],
        how="intersection",
        keep_geom_type=True,
    )
    inter["aire"] = inter.area
    agg = inter.groupby(["carreau_id", "classe"])["aire"].sum().unstack(fill_value=0.0)

    def frac(*classes: str):
        s = pd.Series(0.0, index=agg.index)
        for c in classes:
            if c in agg.columns:
                s = s + agg[c]
        return (s / CARREAU_AIRE_M2).clip(0.0, 1.0).to_numpy()

    return pd.DataFrame(
        {
            "carreau_id": agg.index.to_numpy(),
            "part_vegetal": frac("arboree", "vegetal_bas"),
            "part_impermeable": frac("impermeable"),
            "part_arboree": frac("arboree"),
            "part_eau": frac("eau"),
        }
    )


def finess_counts(carreaux: gpd.GeoDataFrame, etablissements: gpd.GeoDataFrame) -> pd.DataFrame:
    """Nombre d'établissements fragiles (EHPAD/USLD/hôpitaux) par carreau (jointure spatiale, pure).

    Rattache chaque point FINESS au carreau qui le contient (`within`) et compte. Retourne
    `[carreau_id, dens_etab_fragile]` ; les carreaux sans établissement ne figurent pas ici
    (complétés à 0 par le `merge`/`fillna` appelant). Exposition « captive » aux populations
    fragiles institutionnalisées, invisible à la population résidente Filosofi.
    """
    joint = gpd.sjoin(
        etablissements[["geometry"]],
        carreaux[["carreau_id", "geometry"]],
        how="inner",
        predicate="within",
    )
    cnt = joint.groupby("carreau_id").size()
    return pd.DataFrame({"carreau_id": cnt.index.to_numpy(), "dens_etab_fragile": cnt.to_numpy()})


def recharge_par_carreau(carreaux: gpd.GeoDataFrame, meso: gpd.GeoDataFrame) -> pd.DataFrame:
    """Anomalie de recharge estivale des nappes par carreau (jointure spatiale carreau→MESO, pure).

    Rattache le point représentatif du carreau à la MESO qui le contient ; aquifères **superposés**
    → moyenne. Retourne `[carreau_id, recharge_estivale]` — anomalie relative médiane (17 membres) ;
    **négatif = recul de recharge = manque d'eau**. Carreaux hors aquifère absents (NaN à l'appel).
    """
    pts = carreaux[["carreau_id", "geometry"]].copy()
    pts["geometry"] = pts.representative_point()
    joint = gpd.sjoin(pts, meso[["recharge_med", "geometry"]], how="inner", predicate="within")
    agg = joint.groupby("carreau_id")["recharge_med"].mean()
    return pd.DataFrame({"carreau_id": agg.index.to_numpy(), "recharge_estivale": agg.to_numpy()})


def build(
    dep: str = "all",
    interim_dir: Path = INTERIM_DIR,
    with_ocsge: bool = True,
    with_bdnb: bool = True,
    with_finess: bool = True,
    with_driaseau: bool = True,
) -> Path | None:
    """Génère `carreau_indics` pour un département. Retourne le chemin écrit.

    Enrichit selon disponibilité : capacité (OCS GE : `part_vegetal`, `part_impermeable`) et
    sensibilité (BDNB : `part_dpe_fg` — part de logements passoires F/G). Une couche absente pour
    un département est simplement omise (l'indice compose sans, cf. `index.build`).
    """
    if dep == "all":
        raise NotImplementedError("zonal.build : dérouler par département (--dep XX).")

    grille_path = GRILLE_DIR / f"dep={dep}" / "grille_carreau.parquet"
    if not grille_path.exists():
        raise FileNotFoundError(
            f"grille_carreau absente pour dep={dep} — lancer `make grid` d'abord"
        )
    grille = gpd.read_parquet(grille_path)
    ids = set(grille["carreau_id"])

    dept_poly = admin_express.load_departement(dep)
    bbox = tuple(dept_poly.total_bounds)
    carreaux = filosofi.read_carreaux(bbox=bbox)
    indics = compute_indics(carreaux, carreau_ids=ids)

    if with_ocsge:
        try:
            couverture = ocsge.read_couverture(dep)
            frac = ocsge_fractions(grille[["carreau_id", "geometry"]], couverture)
            indics = indics.merge(frac, on="carreau_id", how="left")
            cap_cols = ["part_vegetal", "part_impermeable", "part_arboree", "part_eau"]
            indics[cap_cols] = indics[cap_cols].fillna(0.0)
        except Exception as exc:  # OCS GE indisponible pour ce dép → sans bloc capacité
            print(f"⚠️  OCS GE indisponible pour dep={dep} ({exc}) → indics sans capacité")

    if with_bdnb:
        try:
            batiments = bdnb.read_dpe(dep)
            frac = bdnb.dpe_fraction(grille[["carreau_id", "geometry"]], batiments)
            indics = indics.merge(frac, on="carreau_id", how="left")
            indics["part_dpe_fg"] = indics["part_dpe_fg"].fillna(0.0)
        except Exception as exc:  # BDNB indisponible → sensibilité sans DPE F/G
            print(f"⚠️  BDNB indisponible pour dep={dep} ({exc}) → indics sans DPE F/G")

    if with_finess:
        try:
            etabs = finess.load(dep)
            cnt = finess_counts(grille[["carreau_id", "geometry"]], etabs)
            indics = indics.merge(cnt, on="carreau_id", how="left")
            indics["dens_etab_fragile"] = indics["dens_etab_fragile"].fillna(0).astype(int)
        except Exception as exc:  # FINESS indisponible → exposition sans établissements fragiles
            print(f"⚠️  FINESS indisponible pour dep={dep} ({exc}) → indics sans dens_etab_fragile")

    if with_driaseau:
        try:
            meso = driaseau.load()
            rec = recharge_par_carreau(grille[["carreau_id", "geometry"]], meso)
            indics = indics.merge(rec, on="carreau_id", how="left")
            # Carreau hors aquifère → 0 (neutre) : évite qu'il s'affiche en « sécheresse » (rampe
            # divergente centrée sur 0). Conflate « pas de nappe » et « recharge stable » (assumé).
            indics["recharge_estivale"] = indics["recharge_estivale"].fillna(0.0)
        except Exception as exc:  # DRIAS-Eau indisponible → indics sans recharge des nappes
            print(f"⚠️  DRIAS-Eau indisponible dep={dep} ({exc}) → sans recharge_estivale")

    out_dir = interim_dir / f"dep={dep}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "carreau_indics.parquet"
    indics.to_parquet(out_path, index=False)
    print(f"carreau_indics dep={dep}: {len(indics)} carreaux, cols={list(indics.columns)}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dep", default="all")
    parser.add_argument("--no-ocsge", action="store_true", help="sans le bloc capacité OCS GE")
    parser.add_argument("--no-bdnb", action="store_true", help="sans le DPE F/G (BDNB)")
    args = parser.parse_args()
    build(dep=args.dep, with_ocsge=not args.no_ocsge, with_bdnb=not args.no_bdnb)


if __name__ == "__main__":
    main()
