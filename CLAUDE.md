# Cartographie fine de la vulnérabilité climatique — France

Pipeline de production d'une carte **infra-communale (carreau 200 m)** de la vulnérabilité
au changement climatique sur la **France métropolitaine + Corse**, à partir de données
publiques, en traitant le climat futur comme une **distribution** (ensemble de 17 membres).

Cadrage complet, catalogue de sources et modalités d'accès : **@docs/PROJECT.md**
Plan de travail par phases : voir `docs/PROJECT.md` §13 (le plan n'est pas dupliqué ici, il évolue).

## Périmètre v1 (ne pas déborder sans accord explicite)

- **Dans le scope** : métropole + Corse ; maille carreau INSEE 200 m ; aléa **chaleur** ;
  horizon **+2,7 °C** (TRACC) ; partition de calcul **par département**.
- **Hors scope** (extensions, même chaîne) : DROM ; autres aléas (inondation, sécheresse,
  feu, RGA, submersion) ; modulateur satellitaire LST national ; microclimat fin ; temps réel.

## Règles impératives

Ces règles priment sur toute impulsion contraire. En cas de doute, s'y tenir et demander.

1. **Squelette d'abord.** Monter un tuyau complet et minimal (grille → 1 aléa → 1 sensibilité →
   indice → 1 carte) AVANT de densifier. Ne jamais brancher une couche tant que le bout-en-bout
   ne tourne pas.
2. **Une couche à la fois.** Une couche de données par PR / par étape, testée avant la suivante.
3. **Propager l'ensemble, pas la moyenne.** Calculer l'indice **membre par membre** (17), puis
   résumer par quantiles. Ne JAMAIS moyenner l'ensemble avant l'indice (indicateurs à seuil non
   linéaires : moyenne de l'indice ≠ indice de la moyenne).
4. **Toujours deux sorties.** Produire une carte de *niveau* (médiane) ET une carte de
   *robustesse* (accord inter-membres). Ne pas livrer un niveau sans sa robustesse.
5. **Garder les couches séparables.** Conserver chaque sous-indice (aléa / exposition /
   sensibilité / capacité). Ne pas réduire prématurément à un score global unique.
6. **Restituer l'incertitude.** Propager et afficher : carreaux INSEE imputés (< 11 ménages),
   dispersion inter-membres, millésimes. Pas de fausse précision.
7. **Pondérations explicites.** Toutes les pondérations d'indice vivent dans `config/weights.yaml`,
   jamais en dur dans le code. Fournir une analyse de sensibilité aux poids.
8. **DRIAS = dépôt manuel.** NE PAS tenter de télécharger DRIAS/DRIAS-Eau automatiquement
   (compte requis, pas d'API). Le pipeline lit un jeu figé déposé dans `data/raw/drias/`.
   Voir `.claude/rules/ingestion.md`.
9. **Rester sur l'open data.** BDNB : sous-ensemble open uniquement (pas d'« ayant-droit »).
10. **Ne pas committer de données.** `data/` est git-ignoré. Aucune clé/API dans le dépôt.
11. **S3 = base de vérité des données.** Le `data/` local est **jetable** (l'environnement peut
    être détruit à tout moment) : les données persistent sur le S3 MinIO sous le préfixe projet
    **`s3://nathannoug/vulnclim/{raw,interim,processed}/`**. Les connecteurs lisent S3 **en
    priorité** et ne rappellent la source officielle qu'en dernier recours (puis repoussent le
    brut sur S3). Voir `.claude/rules/ingestion.md` et `src/ingestion/storage.py`. Credentials
    STS via l'environnement (`MC_HOST_s3`), jamais en dur, jamais committés.

## Stack

- Python (gérer l'env avec `uv`).
- Géo : `geopandas`, PostGIS **ou** GeoParquet, `rasterio`, `rasterstats` / `exactextract`.
- Climat : `xarray` / `rioxarray` (NetCDF).
- Analytique / ensemble : **DuckDB** sur **Parquet** partitionné (pas ClickHouse en v1).
- Rendu (pilote pérenne) : **PostGIS** (miroir servi) + **Martin** (MVT à la volée, LOD) ; front
  **MapLibre**. **PMTiles** (`tippecanoe`) = fallback offline. Le crunch reste DuckDB/Parquet.
- Qualité : `ruff` (lint+format), `pytest`.

## Structure du dépôt

```
.
├─ CLAUDE.md                 # ce fichier
├─ pyproject.toml
├─ Makefile                  # cibles du pipeline (make grid, make hazard, ...)
├─ config/
│  ├─ sources.yaml           # 1 entrée par source (cf. docs/PROJECT.md Annexe A)
│  └─ weights.yaml           # pondérations de l'indice (explicites)
├─ data/                     # git-ignoré
│  ├─ raw/                   # sources brutes ; DRIAS déposé à la main dans raw/drias/
│  ├─ interim/               # Parquet partitionné par département
│  └─ processed/             # table de résultats effondrée + PMTiles
├─ src/
│  ├─ grid/                  # grille 200 m par département (référentiel)
│  ├─ ingestion/             # 1 connecteur par source (auto) + drop manuel DRIAS
│  ├─ hazard/                # aléa par membre (DRIAS + modulateur LCZ/LST enfichable)
│  ├─ zonal/                 # statistiques zonales / jointures → carreau
│  ├─ index/                 # normalisation, composition, quantiles, robustesse
│  └─ export/                # tuiles PMTiles + sorties carto
├─ docs/
│  └─ PROJECT.md             # cadrage complet = source de vérité
├─ .claude/rules/
│  └─ ingestion.md           # règles path-scoped pour src/ingestion/**
└─ tests/
```

## Modèle de données (voir docs/PROJECT.md §12)

- `grille_carreau` — référentiel : `carreau_id`, `dep`, `geometry`, `pop`, `flag_impute`.
- `alea_membre` — **table longue** avec dimension membre (1..17), Parquet partitionné `dep/alea/horizon`.
- `carreau_indics` — indicateurs statiques (exposition / sensibilité / capacité), sans membre.
- `vulnerabilite_resultat` — **table servie** effondrée : médiane, P10, P90, accord inter-membres.

## Méthode de travail

- Chaque étape du pipeline est **idempotente** et **rejouable** par département.
- Documenter le **millésime** de chaque source consommée.
- Écrire des instructions/scripts, pas des notebooks jetables, pour tout ce qui est reproductible.
- Commits conventionnels ; une couche de données = un lot cohérent testé.
- Avant d'ajouter une source, vérifier son régime d'accès dans `docs/PROJECT.md` Annexe A.

## Amorçage (première session utile)

Démarrer par la **Phase 0** (docs/PROJECT.md §13) : grille 200 m nationale partitionnée par
département + 1 indicateur chaleur DRIAS (déposé dans `data/raw/drias/`) + part des 75+ (Filosofi,
natif) → indice trivial → une carte. Objectif : valider la plomberie, pas la pertinence.