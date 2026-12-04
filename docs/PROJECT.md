# Cartographie fine de la vulnérabilité climatique — France (métropole + Corse)
## Document de cadrage : objectifs, périmètre, données, méthode et découpage des tâches

*Version de travail — juillet 2026. À versionner au fil du projet.*

---

## 1. Objectifs & livrables

**Objectif.** Produire une cartographie **infra-communale (maille 200 m)** de la vulnérabilité au changement climatique sur la France métropolitaine et la Corse, à partir de **données publiques**, en traitant le climat futur non comme une valeur mais comme une **distribution** (ensemble de projections).

**Livrables visés.**

1. Un **socle de données harmonisé** au carreau 200 m, national, reproductible.
2. Un **indice de vulnérabilité** décomposé par bloc (aléa / exposition / sensibilité / capacité d'adaptation) et un indice global, **avec incertitude**.
3. Des **sorties cartographiques** en double lecture : carte de *niveau* et carte de *robustesse* (accord inter-modèles).
4. Un **pilote « chaleur » bout-en-bout**, validé qualitativement contre les événements passés.

**Principes produit** (non négociables) : garder les couches **séparables** (pas seulement un score agrégé) ; **restituer l'incertitude** ; chaîne **reproductible et versionnée**.

---

## 2. Périmètre

**Dans le périmètre (v1)**
- Emprise : **France métropolitaine + Corse**.
- Maille : **carreau INSEE 200 m**.
- Unité de traitement : **département** (le national est calculé en tuiles, pas en un bloc — voir §11).
- Aléa pilote : **chaleur**.
- Horizon : **+2,7 °C** (niveau TRACC associé à ~2050), extensible à +2 °C et +4 °C.
- Traitement de l'ensemble : **17 membres** conservés pour l'aléa chaleur.

**Hors périmètre pour commencer** (extensions planifiées, même chaîne)
- **DROM** — couverture des données plus inégale ; traités en extension.
- **Autres aléas** (inondation, sécheresse/étiage, feu, retrait-gonflement des argiles, submersion) — la chaîne est conçue pour les accueillir sans refonte.
- **Modulateur de chaleur satellitaire national (LST)** — chantier de télédétection à part ; branché comme **étape enfichable** une fois la source arbitrée (voir §13, Phase 3).
- Microclimat urbain fin (modélisation physique), temps réel.

---

## 3. Principe directeur

On décompose le risque à la manière du GIEC :

> **Risque = Aléa × Exposition × Vulnérabilité**, où **Vulnérabilité = Sensibilité × (défaut de) Capacité d'adaptation**.

Toutes les couches, quelles que soient leur nature et leur résolution native, sont ramenées sur une **grille commune** servant de dénominateur :

- **Carreau INSEE 200 m** — retenu : la maille la plus fine où l'on dispose déjà de socio-économique ouvert (Filosofi), donc l'ancrage naturel de la sensibilité.
- *(Alternative écartée pour v1 : grille hexagonale H3, utile pour du multi-échelle mais sans le socle socio-éco natif.)*

Le vrai travail méthodologique n'est pas de trouver la donnée (elle existe) mais de **réconcilier des mailles hétérogènes** : climat à ~8 km, socio-économique à 200 m, bâtiment à l'objet. Voir §10.

### Comment lire la colonne « → carreau 200 m »

- **Native** : la donnée est déjà au carreau, rien à faire.
- **Statistique zonale** : on agrège une couche plus fine (raster ou objets) dans chaque carreau (moyenne, part de surface, densité, comptage).
- **Ventilation dasymétrique** : on redistribue une donnée grossière (ex. climat 8 km) à l'intérieur des carreaux en s'appuyant sur une couche fine (bâti, population) plutôt qu'uniformément.
- **Jointure hydrographique** : pour l'eau, on rattache la valeur d'un tronçon / d'une station / d'un bassin aux carreaux qu'il recouvre.
- **Affectation commune → carreaux** : on descend une valeur communale sur tous ses carreaux (dernier recours, perd la finesse infra-communale).

---

## 4. Bloc A — ALÉA : projections climatiques (le futur, cadre TRACC)

Référentiel national d'adaptation : **TRACC** (+2 °C en 2030, +2,7 °C en 2050, +4 °C en 2100 pour l'Hexagone), commun à tous les secteurs.

**Point clé : une projection n'est pas une valeur, c'est une distribution.** Explore2 fournit **17 membres** (chaînes EURO-CORDEX ajustées en biais, membre par membre). On conserve l'ensemble — voir §4.1 — au lieu de le réduire à sa moyenne, car la dispersion est de l'information de premier ordre pour l'adaptation, pas un simple caveat.

| Source | Producteur | Contenu utile | Maille native | Format / accès | Licence | → carreau 200 m |
|---|---|---|---|---|---|---|
| **DRIAS – les futurs du climat** | Météo-France (IPSL, CERFACS, CNRM) | T° moyenne/max, canicules, précipitations, assèchement des sols, jours à risque de feu ; **ensemble de 17 membres** (Explore2 / DRIAS-2020), aligné TRACC | ~8 km (grille SAFRAN) | NetCDF, CSV ; portail + téléchargement | Ouverte (Etalab) | **Par membre** → distribution, puis ventilation dasymétrique + descente d'échelle locale |
| **DRIAS-Eau (projet Explore2)** | Météo-France, INRAE, OFB | Débits, étiages, recharge des nappes, en projection ; **ensemble multi-modèles** | Tronçons / stations / maille 8 km | NetCDF, CSV | Ouverte | **Par membre** → distribution, puis jointure hydrographique (bassin versant) |
| **Climadiag Commune** | Météo-France | ~20 indicateurs (climat, feux, chaleur, agri, tourisme) aux horizons 2030/2050/2100 | Commune / EPCI | Consultation, fiches PDF | Ouverte | Affectation commune → carreaux |
| **Climadiag Agriculture & Forêt** | Météo-France | Indicateurs agro-climatiques et sylvicoles (jeu TRACC-2023, 17 modèles Explore2) | ~8 km | Application, données | Ouverte | Statistique zonale / dasymétrique |
| **ClimatHD** | Météo-France | Climat passé + futur, national et régional | National / régional | Consultation | Ouverte | Contexte seulement (trop grossier) |

### 4.1 Traiter le futur comme une distribution

« La variance » recouvre quatre choses qu'on ne gère pas de la même façon :

- **Dispersion inter-modèles** — les 17 membres ne disent pas la même chose ; mesure notre ignorance sur la réponse régionale du climat. **À conserver en priorité.**
- **Variabilité interne (naturelle)** — fluctuations chaotiques indépendantes du forçage ; pèse surtout à horizon proche (2030) et sur les extrêmes.
- **Incertitude de scénario** — **déjà neutralisée** par l'approche TRACC : on raisonne « à +2,7 °C » quel que soit le moment où on y arrive, et non « en 2050 selon tel scénario d'émissions ». Choix assumé, pas un oubli.
- **Étalement de la distribution** — sous réchauffement, ce n'est pas que la moyenne qui glisse, c'est la **queue** qui s'étale : canicules, étiages sévères, jours > 35 °C bougent bien plus que la moyenne annuelle. Ne regarder que des moyennes revient à rater l'essentiel.

En pratique :

1. **Calculer l'indice membre par membre** (les 17), puis résumer la distribution par carreau — ne jamais agréger l'ensemble *avant* l'indice (indicateurs à seuil non linéaires, voir §10).
2. **Restituer un triplet par carreau et par horizon** : médiane, quantile bas (~10 %), quantile haut (~90 %).
3. **Deux cartes distinctes** : le *niveau* d'aléa et la *robustesse* (accord inter-modèles / part de membres franchissant un seuil).
4. **Privilégier des indicateurs d'extrêmes / seuils** plutôt que des moyennes, là où la variance mord.

> **Médiane ou quantile haut ?** Pour décrire le futur « probable » → médiane. Pour **dimensionner une mesure d'adaptation** (logique de précaution) → viser le quantile haut : on se protège du plausible défavorable, pas du cas médian. Le choix dépend de l'usage et doit être explicite sur la carte.

**Note résolution.** ~8 km ne « voit » pas l'îlot de chaleur urbain. Pour l'aléa chaleur en ville, compléter par une couche de température de surface satellitaire (voir Bloc E), traitée comme étape enfichable (§13).

---

## 5. Bloc B — ALÉA : risques observés & réglementaires (le présent)

| Source | Producteur | Contenu utile | Maille native | Format / accès | Licence | → carreau 200 m |
|---|---|---|---|---|---|---|
| **Géorisques** | MTE / BRGM | Retrait-gonflement des argiles (RGA, carte mise à jour par arrêté du 9 janv. 2026 pour intégrer le climat), remontée de nappe, zones inondables / TRI, mouvements de terrain (BDMvt), cavités (BDCavités), sismicité | Variable : parcelle (argiles, sismique), commune (PPR, catnat) | Téléchargement national/départemental + **API** | Ouverte (Etalab) | Rasterisation + statistique zonale ; API pour requête ciblée |
| **Gaspar / arrêtés catnat** (via Géorisques) | MTE | Reconnaissances de catastrophe naturelle depuis 1982 | Commune | CSV / API | Ouverte | Sert surtout à la **calibration** (Bloc F) |
| **Hub'eau (Eaufrance)** | OFB, BRGM | APIs : hydrométrie (débits), piézométrie / nappes (ADES), prélèvements en eau (BNPE), qualité | Stations ponctuelles + séries temporelles | API REST JSON | Ouverte | Interpolation + jointure hydrographique |
| **BDIFF** | Ministère Agriculture | Base de données sur les incendies de forêt (historique) | Commune / événement | Téléchargement | Ouverte | Densité par carreau (historique feux) |
| **Indicateur national de l'érosion côtière** | Cerema | Évolution du trait de côte, recul | Linéaire côtier | Téléchargement / consultation | Ouverte | Jointure aux carreaux littoraux |
| **InfoTerre** | BRGM | Géologie, sous-sol, forages (contexte RGA, nappes) | Vectoriel géologique | Portail / WMS-WFS | Ouverte | Contexte / statistique zonale |

---

## 6. Bloc C — EXPOSITION (qui et quoi est exposé)

| Source | Producteur | Contenu utile | Maille native | Format / accès | Licence | → carreau 200 m |
|---|---|---|---|---|---|---|
| **Filosofi carroyé 200 m** | INSEE | Population, nb de ménages, structure par âge, logement | **200 m** | CSV, shapefile (data.gouv / INSEE) | Ouverte | **Native** (maille de référence) |
| **Recensement (IRIS / carreaux population)** | INSEE | Population, CSP, logement, mobilités | IRIS + carreau | CSV / API | Ouverte | Native / statistique zonale |
| **BD TOPO** | IGN | Bâti (emprise, hauteur), réseaux routiers/ferrés, hydro, équipements ; identifiant RNB | Objet, précision métrique | GPKG, WFS | Ouverte (Etalab) | Statistique zonale (densité bâti, hauteur moy., linéaire réseau) |
| **BDNB** | CSTB | 32 M de bâtiments : âge, usage, surface, DPE, **indicateur de surchauffe / vulnérabilité canicule** | Bâtiment | GPKG, CSV, **API** (sous-ensemble open) | Ouverte (BDNB Open) ; « ayant-droit » pour fichiers fonciers | Agrégation bâtiments → carreau |
| **RPG (Registre Parcellaire Graphique)** | IGN / ASP | Parcelles agricoles + groupes de cultures (annuel) | Parcelle / îlot | GPKG, SHP | Ouverte | Part de surface agricole / type par carreau |
| **BD Forêt v2** | IGN | Peuplements forestiers par type | Polygone | GPKG, SHP | Ouverte | Part de surface forestière par carreau |
| **FINESS** | Ministère Santé | Établissements de santé et médico-sociaux (EHPAD, hôpitaux…) | Point / adresse | CSV (data.gouv) | Ouverte | Comptage / accessibilité par carreau |

---

## 7. Bloc D — SENSIBILITÉ (ce qui transforme un aléa en dommage)

| Source | Producteur | Contenu utile | Maille native | Format / accès | Licence | → carreau 200 m |
|---|---|---|---|---|---|---|
| **Filosofi carroyé 200 m** | INSEE | Part des 65+/75+, part des <5 ans, taux de pauvreté, niveau de vie, part de logement social, ancienneté du logement, ménages d'une personne | **200 m** | CSV / SHP | Ouverte | **Native** |
| **BDNB** | CSTB | Qualité thermique (étiquette DPE), passoires, confort d'été, matériaux constructifs | Bâtiment | GPKG / API | Ouverte | Agrégation bâtiments → carreau |
| **Recensement** | INSEE | Motorisation, statut d'occupation, isolement | IRIS | CSV | Ouverte | Statistique zonale |

*La sensibilité est le principal « chaînon manquant » des cartes existantes, souvent limitées à l'aléa/exposition. C'est là que Filosofi + BDNB font la différence à fine résolution.*

---

## 8. Bloc E — CAPACITÉ D'ADAPTATION & facteurs atténuants

| Source | Producteur | Contenu utile | Maille native | Format / accès | Licence | → carreau 200 m |
|---|---|---|---|---|---|---|
| **OCS GE** | IGN (Cerema, INRAE) | Couverture / usage du sol : imperméabilisation, végétation, sols nus — **France entière depuis oct. 2025**, 2 millésimes | Vecteur, précision métrique | GPKG, WFS (Géoplateforme) | Ouverte | Part imperméable / végétalisée par carreau |
| **Température de surface (LST)** | Landsat 8/9, Sentinel-3, Copernicus / Theia (CNES) | Îlot de chaleur urbain observé | 30 m – 1 km | Raster (GeoTIFF) | Ouverte | Rasterisation → moyenne par carreau |
| **NDVI / canopée** | Sentinel-2 (Theia), couches canopée locales | Densité de végétation, ombrage | 10 m | Raster | Ouverte | Statistique zonale |
| **LCZ (Zones climatiques locales)** | **Cerema** (service LCZ) / WUDAPT | Typologie morpho-climatique urbaine, exposition à l'îlot de chaleur ; **88 aires urbaines, ~12 000 communes** | ~100 m / quartier | Données + cartes | Ouverte | Rasterisation / jointure par carreau |
| **RGE ALTI (MNT)** | IGN | Relief : altitude, pente, exposition | 1 m / 5 m | Raster | Ouverte | Statistique zonale (pente, altitude moy.) |
| **Corine Land Cover** | Copernicus | Occupation du sol (complément européen, comparabilité) | 100 m / 25 ha | Raster / vecteur | Ouverte | Statistique zonale |

---

## 9. Bloc F — CALIBRATION / VALIDATION (le passé, pour tester l'indice)

| Source | Producteur | Usage | Maille | Accès |
|---|---|---|---|---|
| **Gaspar / arrêtés catnat (1982→)** | MTE (via Géorisques) | Back-tester : les zones classées « très vulnérables » sont-elles celles qui ont historiquement subi des sinistres ? | Commune | CSV / API |
| **Surmortalité & exposition canicule** | Santé publique France | Caler l'aléa chaleur sur des impacts sanitaires observés | Département | Consultation / open data |
| **Base des événements dommageables** | SDES / BARPI | Historique des événements naturels graves | Commune / événement | Téléchargement |

---

## 10. Méthode : réconcilier les mailles & construire l'indice

Le point critique. Trois régimes de résolution à faire cohabiter :

1. **Climat (~8 km)** → beaucoup plus grossier que la grille cible. Ne pas ventiler uniformément : utiliser une **ventilation dasymétrique** (pondérer par le bâti / la population), et pour la chaleur urbaine, **corriger localement** avec la LST satellitaire et/ou les LCZ, qui captent l'îlot de chaleur invisible aux projections.
2. **Socio-économique (200 m)** → maille de référence. Attention au **secret statistique** : sur les carreaux de moins de 11 ménages, la donnée Filosofi est imputée (indicatrice fournie) — à signaler dans les sorties.
3. **Bâtiment / objet** → agrégation ascendante (moyenne pondérée par surface ou par logements) vers le carreau.

**Eau** : logique différente (l'aléa suit le réseau hydrographique, pas la grille). Rattacher débits/étiages/nappes aux **bassins versants** puis aux carreaux qu'ils drainent.

### 10.1 Construction de l'indice

- Normaliser chaque indicateur (min-max ou rangs) sur [0,1].
- **Propager l'ensemble, pas la moyenne.** Calculer l'indice **pour chacun des 17 membres** climatiques, puis résumer la distribution par carreau. Les indicateurs à seuil (nombre de jours de canicule, franchissement d'un étiage) sont **non linéaires** : la moyenne de l'indice ≠ l'indice de la moyenne — agréger les membres trop tôt biaise le résultat (cf. §4.1).
- Composer par bloc (aléa, exposition, sensibilité, capacité d'adaptation) puis en indice global — **mais garder les couches séparables** : un « 7,3/10 » n'est pas actionnable, « forte chaleur × population âgée × faible canopée » l'est.
- **Pondération = choix normatif** : l'expliciter, et fournir une **analyse de sensibilité aux poids** (l'ordre des zones les plus vulnérables change-t-il beaucoup si l'on modifie les poids ?).
- **Deux sorties complémentaires** : une carte de *niveau* (médiane, ou quantile haut selon l'usage) et une carte de *robustesse* (dispersion inter-membres / degré d'accord). « Médian modéré mais forte dispersion » et « modéré, tous les modèles d'accord » n'appellent pas la même décision.
- **Ne pas masquer l'incertitude restante** : carreaux INSEE imputés (< 11 ménages), millésimes non alignés — pas de fausse précision.

---

## 11. Architecture & flux de données

Le national se calcule **par département** (unité de partition), puis se recolle. Ce n'est pas « filtrer vers un territoire » : c'est le produit national, calculé en tuiles pour tenir en mémoire. Deux étages, deux bons outils :

**Étage 1 — build géospatial** (le calcul géo : lecture NetCDF, statistiques zonales, jointures bâtiments→carreaux, ventilation dasymétrique, jointures par bassin).
→ Python + **PostGIS / GeoParquet + GDAL**. Sortie : une **table longue** `(carreau_id, aléa, horizon, membre, valeur)`.

**Étage 2 — analytique / ensemble** (quantiles sur les 17 membres, composition des blocs, rejeu des pondérations).
→ **DuckDB sur Parquet** : pas de serveur, s'embarque dans Python, avale ~1 milliard de lignes, quantiles natifs. *(ClickHouse seulement plus tard si service live multi-utilisateurs / ingestion incrémentale — hors scope v1.)* Sortie : une **table de résultats effondrée** (plus de dimension membre).

**Rendu** — *révisé (pivot pilote pérenne, 2026-07)* : deux voies, la table servie reste la même.
- **Service pérenne (retenu)** : `make load` pousse la table servie (+ agrégats LOD région/dép/commune) dans **PostGIS** ; **Martin** génère les tuiles vectorielles **MVT à la volée** via une fonction SQL zoom-routée (`vulnclim.lod_tiles`) ; front **MapLibre** = 1 source, LOD transparent, filtrage national côté serveur. PostGIS = **miroir servi**, pas moteur de calcul (le crunch reste DuckDB/Parquet).
- **Fallback offline** : **précalcul** de tuiles vectorielles (tippecanoe → **PMTiles**) à partir de la table servie, servies en statique depuis S3.

```
Sources publiques
    │  (ingestion + normalisation, par couche)
    ▼
Build géo par département (PostGIS / GeoParquet)
    │  ── modulateur chaleur LST = étape ENFICHABLE ici (Phase 3) ──
    ▼
Table LONGUE  (carreau × aléa × horizon × membre)   ← l'ensemble vit ici
    │  DuckDB : quantiles + composition indice
    ▼
Table RÉSULTATS effondrée (médiane / P10 / P90 / accord)   ← slim
    │  tippecanoe
    ▼
PMTiles  →  carte MapLibre (niveau + robustesse)
```

**Note volumétrie.** Le facteur « ×17 membres » est **transitoire** : il ne vit que dans la table longue, le temps du calcul. Le produit servi est effondré à quelques statistiques par carreau. On dimensionne donc pour *cruncher* l'ensemble, pas pour l'*héberger*.

---

## 12. Schéma de données (cible)

| Table | Grain | Dimension membre ? | Champs clés | Support |
|---|---|---|---|---|
| `grille_carreau` | carreau 200 m | non | `carreau_id`, `dep`, `geometry`, `pop`, `flag_impute` | référentiel (PostGIS / GeoParquet) |
| `alea_membre` | carreau × aléa × horizon × **membre** | **oui (1..17)** | `carreau_id`, `alea`, `horizon`, `membre`, `valeur_alea` | **table longue** — Parquet partitionné `dep/alea/horizon` |
| `carreau_indics` | carreau 200 m | non | `carreau_id` + exposition & sensibilité & capacité (`pop`, `part_75plus`, `part_dpe_fg`, `part_vegetal`, `part_impermeable`, …) | statique (indépendant de l'ensemble) |
| `vulnerabilite_resultat` | carreau × aléa × horizon | non (effondrée) | `indice_median`, `indice_p10`, `indice_p90`, `accord_inter_membres` + sous-indices par bloc | **table servie** (slim) → PMTiles |

**Convention de matérialisation.** On **matérialise** la table longue en Parquet partitionné le temps d'itérer sur les indicateurs à seuil (rejouable sans tout recalculer), puis on **effondre** vers `vulnerabilite_resultat`. La table servie reste mince.

---

## 13. Découpage des tâches (WBS) & séquencement

Règle d'or : **squelette d'abord**. On monte un tuyau complet et minimal avant de densifier — on ne branche jamais une couche tant que le bout-en-bout ne tourne pas. Cela évite de passer des semaines sur l'ingestion DRIAS sans jamais voir une carte.

> **État au 2026-07-09.** Pilote chaleur **déployé en national** (recette re7) : **2 287 884
> carreaux**, métropole + Corse (96 départements), horizon +2,7 °C. Chaîne bout-en-bout servie en
> live : grille → aléa → indice membre-par-membre → **service pérenne PostGIS + Martin (MVT à la
> volée, LOD région→dép→commune→IRIS→carreau)** → front **MapLibre** (explorateur multicritère façon
> Pappers : ~19 indicateurs sur les 4 blocs, filtres par distribution, export CSV). PMTiles = fallback.
> **Indicateurs densifiés** (vagues A & B, cf. Phase 1). **Analyse de sensibilité aux poids faite**
> (Phase 2, `docs/sensibilite_poids.md`).
> **Le grand manque** : l'aléa tourne encore sur **1 seul membre** climatique (distribution dégénérée)
> — l'ensemble **17 membres** est bloqué sur le **dépôt manuel DRIAS** (pas d'API, règle 8 ; confirmé
> par investigation 2026-07). **Reste aussi** : (1) automatiser le pipeline in-cluster (pont Vault→pod
> non résolu) ; (2) validation Phase 4 (back-test) ; (3) 2e aléa **eau** — *automatisable*, lui, via
> l'API Dataverse Explore2 (voir Annexe A).

**Phase 0 — Socle & squelette national** — ✅ **fait**
- [x] Grille 200 m nationale, partitionnée par département (déroulée sur les 96 déps).
- [x] 1 couche aléa minimale : DRIAS chaleur **brut** (sans LST), 1 membre, +2,7 °C.
- [x] 1 couche sensibilité (part des 65+, Filosofi native) → indice trivial → **une carte nationale servie**.

**Phase 1 — Couches du pilote chaleur** — ✅ *sauf les 17 membres*
- [ ] **Ingestion DRIAS chaleur, 17 membres** → table longue. **BLOQUÉ** : dépôt manuel (règle 8) ; le
      dépôt actuel `raw/drias/` ne contient qu'**1 membre** (ALADIN63/CNRM-CM5, indices chaleur seuls).
- [x] Filosofi : exposition (population) + sensibilité (65+).
- [x] BDNB : part de logements DPE F/G (agrégée bâtiments→carreau).
- [x] OCS GE : part végétalisée / imperméable (capacité) + **arboré / eau** (vague B).
- [x] **Densif vague A** (natif Filosofi) : habitat collectif, grands ménages, familles monoparentales,
      propriétaires, logement social, logement 1945-70.
- [x] **Densif vague B** : FINESS (densité d'établissements fragiles EHPAD/USLD → exposition).

**Phase 2 — Ensemble & indice** *(cœur member-aware ; à densifier avec les 17 membres)*
- [x] Indice **membre par membre**, normalisation min-max, composition par bloc (poids renormalisés).
- [x] Quantiles (médiane, P10, P90) + accord inter-membres (DuckDB) — **dégénéré à 1 membre**.
- [x] **Analyse de sensibilité aux pondérations** (`src/analysis/weight_sensitivity.py`,
      `docs/sensibilite_poids.md`) : indice robuste au voisinage ; **la balance des 4 blocs est le
      levier dominant** ; `dens_etab_fragile`/`population` sans influence sur le classement (→ flag).

**Phase 3 — Modulateur chaleur (enfichable)** — ⏸ différé
- [ ] Composite estival de LST national (mosaïquage, masquage nuages).
- [ ] Branchement en désagrégation dasymétrique du signal DRIAS. *Peut être différé sans bloquer le reste.*

**Phase 4 — Sorties & validation**
- [x] Cartes *niveau* + *robustesse* ; **service pérenne PostGIS + Martin (MVT live, LOD) + front
      MapLibre déployé en re7** (ArgoCD) ; PMTiles = fallback offline.
- [ ] Back-test qualitatif : croiser carreaux « très vulnérables » avec Gaspar / surmortalité canicule
      (validation départementale, donc grossière).

**Phase 5 — Généralisation**
- [ ] **2e aléa = eau** (sécheresse : recharge des nappes / étiage / débit) — **automatisable** via
      l'**API ouverte Dataverse Recherche Data Gouv (Explore2)**, contrairement à la chaleur (mur
      manuel). Branché en **couche autonome** (pas dans l'indice chaleur). Cf. Annexe A, ligne DRIAS-Eau.
- [ ] Multi-horizon (+2 / +4 °C) ; puis DROM.

**Dépendances**
- La **grille** conditionne tout le reste.
- **DRIAS brut** avant LST (LST = raffinement, pas prérequis).
- Les **indicateurs statiques** (Filosofi, BDNB, OCS GE) sont indépendants entre eux → parallélisables.
- La **validation** vient après l'indice.

---

## 14. Hypothèses, limites & risques

**Hypothèses de la v1 (à lever ensuite)**
- Aléa chaleur seul, un seul horizon (+2,7 °C).
- LST = **proxy** d'îlot de chaleur, pas un modèle microclimatique.
- Validation **départementale** (surmortalité) → confirme des tendances, pas du carreau à carreau. *À ne pas sur-vendre.*
- Métropole + Corse uniquement.
- Pondération initiale arbitraire, à éprouver par analyse de sensibilité.

**Risques & parades**

| Risque | Parade |
|---|---|
| Volumétrie (×17 membres) | Partition par département + DuckDB/Parquet ; effondrer tôt |
| LST national = chantier lourd | Étape enfichable, différée ; le pilote tourne sans |
| Millésimes non alignés | Documenter le millésime de chaque couche |
| Licences (BDNB ayant-droit, fichiers fonciers) | Rester sur le sous-ensemble open en v1 |
| Fausse précision | Toujours publier la robustesse à côté du niveau |

---

## 15. Points de vigilance transverses

- **Licences** : la quasi-totalité est en licence ouverte (Etalab). Exceptions à surveiller : BDNB « ayant-droit » (fichiers fonciers Cerema), certaines couches locales OCS GE.
- **Millésimes non alignés** : Filosofi, BDNB (3 mises à jour/an), OCS GE (tous les 3 ans), projections DRIAS n'ont pas les mêmes dates de référence — documenter le millésime de chaque couche.
- **Outre-mer** : **hors périmètre v1**. Pour l'extension : DRIAS décline progressivement la TRACC pour les DROM, OCS GE les couvre, mais Filosofi/BDNB y sont plus limités.
- **Volumétrie** : à la maille 200 m, la France = ~2,3 M de carreaux peuplés. Traitement tuilé par département (pas de tout-en-mémoire).

---

## 16. Chaîne technique (stack)

- **Lecture climat** : `xarray` / `rioxarray` (NetCDF DRIAS / DRIAS-Eau).
- **Vecteur & grille** : `geopandas`, PostGIS / GeoParquet ; grille de référence = carreaux INSEE.
- **Raster** : `rasterio`, `rasterstats` / `exactextract` (statistique zonale précise).
- **Analytique / ensemble** : **DuckDB** sur Parquet partitionné.
- **Exploration** : QGIS.
- **Service pérenne (retenu)** : **PostGIS** (miroir servi) + **Martin** (tuiles vectorielles MVT à
  la volée, fonction SQL zoom-routée `vulnclim.lod_tiles`, LOD) ; front **MapLibre**. Déployé re7
  (ArgoCD/GitOps). Cf. §11.
- **Tuiles & rendu (fallback offline)** : `tippecanoe` → **PMTiles**.
- **Analyse** : `numpy`/`pandas` (ex. sensibilité aux poids, `src/analysis/`).

---

## 17. Definition of Done — pilote « chaleur »

Le pilote est « fait » quand on a :

1. Une **carte nationale** (métropole + Corse), au **carreau 200 m**, de la vulnérabilité à la chaleur à **+2,7 °C** ;
2. En **double sortie** : niveau (médiane) **et** robustesse (accord inter-membres) ;
3. **Reproductible** : chaîne rejouable de bout en bout à partir des sources publiques ;
4. **Documentée** : millésimes, hypothèses et pondérations explicites ;
5. **Éprouvée** : back-test qualitatif contre les événements passés.

---

## Annexe A — Accès aux données (modalités concrètes)

« Open data » ne signifie pas « récupérable par script ». La colonne décisive pour le pipeline est **Automatisable ?** : le national peut-il être alimenté par un connecteur automatique, ou faut-il une étape manuelle (compte + commande) ?

| Source | Canal d'accès | Point d'entrée | Formats | Compte / clé | Granularité | Automatisable ? | Pièges |
|---|---|---|---|---|---|---|---|
| **INSEE Filosofi 200 m** | Téléchargement fichier | insee.fr (fiche millésime) + data.gouv | CSV, Shapefile (zip national) | Non | National (1 fichier) | **Oui** (`curl`/`wget`) | Carreaux < 11 ménages imputés ; vérifier le dernier millésime |
| **DRIAS – futurs du climat** | Portail « Espace Données & Produits » | drias-climat.fr/commande | NetCDF, CSV | **Compte requis** | Domaine complet (accès simplifié) ou zone (perso) | **Partiel** — compte + commande par formulaire, puis lien de téléchargement ; **pas d'API REST publique** | Jeu **TRACC-2023 = 17 simulations** ; télécharger une fois, figer en local |
| **DRIAS-Eau** *(portail)* | Portail « Données & Produits » | drias-eau.fr/commande | NetCDF, CSV | **Compte requis** | Grille SIM2 + ~850 points de débit | **Partiel** (idem DRIAS) | Même logique de « drop » manuel |
| **Explore2 hydro** *(Dataverse)* | **API REST ouverte** | `entrepot.recherche.data.gouv.fr/api` (`/api/search?subtree=explore2`, `/api/access/datafile/{id}`) ; collection `explore2-tracc` | NetCDF, **SHP**, Parquet, PDF | **Non** (Etalab 2.0) | Nappes (MESO), débits (réseau réf.), stations | **OUI** (vérifié 2026-07) | **Voie scriptable pour l'eau** (contrairement à la chaleur atmosphérique). Indexé par **RCP** (pas nativement TRACC) → mapper RCP→+2,7 °C, documenter. Recharge nappes = SHP par MESO (dispo) ; débit/étiage = réseau. Volumes lourds (recharge ~6 Go) |
| **IGN** (BD TOPO, RGE ALTI, OCS GE, RPG, BD Forêt) | Géoplateforme | cartes.gouv.fr (catalogue) ; flux `data.geopf.fr` ; **API de téléchargement Atom** | GPKG, SHP, GeoTIFF ; flux WFS/WMS/WMTS/TMS | Non | Par département / dalle | **Oui** (API Atom `GetCapabilities`, ~10 req/s) | `geoservices.ign.fr` fermé le 26/03/2026 → pointer sur cartes.gouv.fr / `data.geopf.fr` |
| **BDNB** (CSTB) | Téléchargement + **API** | bdnb.io ; data.gouv ; API | GPKG, CSV, dump ; API | **Open sans auth** (10 000 req/mois) ; clé pour offres étendues | Par département ou national | **Oui** | Rester sur le sous-ensemble **open** ; « ayant-droit » pour les fichiers fonciers |
| **Géorisques** | Téléchargement + **API** | georisques.gouv.fr (bases-de-données) ; `/doc-api` | SHP, CSV, GeoJSON ; API | Non (API sans clé pour l'essentiel) | National / région / département | **Oui** | Remontée de nappe = risque distinct désormais ; carte RGA MàJ arrêté 01/2026 |
| **Hub'eau** (débits, nappes, prélèvements) | **API REST** | `hubeau.eaufrance.fr/api` (hydrométrie `/v2`, niveaux_nappes `/v1`, prélèvements `/v1`) | JSON, GeoJSON, CSV | Non | Requête par station / commune / département | **Oui** | Pagination à profondeur limitée ; temps réel = historique 1 mois (obs. élaborées = tout l'historique) ; prélèvements < 10 000 m³ non déclarés |
| **FINESS** | Téléchargement fichier | data.gouv | CSV | Non | National | **Oui** | Géocodage des adresses à faire |
| **Santé publique France** (validation) | Open data | data.gouv / SpF | CSV | Non | Département | **Oui** | Maille départementale (validation grossière) |
| **LST / Sentinel** (modulateur chaleur) | API satellite | Copernicus Data Space / CDS / Theia (CNES) | GeoTIFF, NetCDF | **Compte + clé API** | Tuiles / dalles | **Oui** mais **lourd** | Chantier mosaïquage + masquage nuages (Phase 3) |
| **Climadiag** (Commune / Agri / Forêt) | Appli web + fiches | meteofrance ; climadiag-agriculture.fr | PDF (Commune) ; données (Agri/Forêt) | Non | Commune / EPCI | **Non** (Commune = PDF) / partiel (Agri) | **Dérivé de DRIAS/TRACC** → pour le pipeline, lire DRIAS directement plutôt que Climadiag |
| **ClimatHD** | Visualisation web | meteofrance | — (viz) | Non | National / régional | **Non** | Outil de contexte, pas une source pour le pipeline |
| **Recensement INSEE** (IRIS / carreaux) | Téléchargement fichier | insee.fr + data.gouv ; géométries IRIS GE (IGN) | CSV ; SHP (IRIS) | Non | Commune / IRIS | **Oui** | IRIS ≠ carreau → statistique zonale |
| **Gaspar / catnat** | Téléchargement + API | data.gouv (base Gaspar) ; Géorisques | CSV, SHP | Non | Commune | **Oui** | Arrêtés depuis 1982 (sert à la validation) |
| **BDIFF** (feux) | Appli web + export | bdiff.agriculture.gouv.fr/incendies ; data.gouv | CSV (zip) | Non | Commune (depuis 2006) | **Oui** (filtre + export CSV) | Année en cours non diffusée |
| **Érosion côtière** (Cerema) | Téléchargement + WebGIS | geolittoral.developpement-durable.gouv.fr | SHP (linéaire) | Non | Département / linéaire côtier | **Oui** | Indicateur passé + projections 2050/2100 |
| **InfoTerre** (BRGM) | Flux OGC + téléchargement | infoterre.brgm.fr ; WMS/WFS BRGM | Vecteur ; WMS/WFS | Non | National / feuille | **Oui** (flux OGC) | Contexte géologique (sous-sol, forages) |
| **LCZ** (Cerema) | Service + données | Cerema (service LCZ) | Données + cartes | Non | Quartier — **88 aires urbaines / ~12 000 communes** | **Oui** | **Couche d'exposition îlot de chaleur prête à l'emploi** — atout majeur du pilote ; urbain dense seulement, pas le rural |
| **NDVI / canopée** | API satellite | Theia (CNES) / Copernicus Data Space | GeoTIFF | **Compte + clé API** | Tuiles | **Oui** mais lourd | Même régime que LST |
| **Corine Land Cover** | Téléchargement | Copernicus CLMS ; copie SDES / data.gouv | Vecteur / raster | Compte CLMS (ou copie data.gouv sans compte) | National | **Oui** | Complément grossier (25 ha) — OCS GE préféré |
| **Événements dommageables** (BARPI) | Base consultable | aria.developpement-durable.gouv.fr ; SDES | Consultation / extraits | Non | Événement / commune | **Partiel** (base de recherche, pas bulk open) | Pour la validation qualitative |

### A.1 Deux régimes d'accès → une couche d'ingestion à deux vitesses

- **Scriptable direct** (INSEE, IGN Géoplateforme, Géorisques, Hub'eau, BDNB, FINESS, SpF) → **connecteurs automatiques** dans le pipeline, rejouables.
- **Compte + commande** (DRIAS **atmosphérique** = chaleur) → **étape semi-manuelle isolée** : on télécharge une fois le jeu TRACC-2023, on le **fige et le versionne** dans `raw/drias/`, et le pipeline lit ce local. On n'automatise pas l'obtention, on automatise tout ce qui suit. *(Investigation 2026-07 : aucun accès scriptable au jeu chaleur exact — ni THREDDS/OPeNDAP, ni API DRIAS, ni miroir data.gouv bulk ; CDS = produit alternatif ≠ TRACC. La règle 8 tient pour la chaleur.)*
- **Scriptable pour l'EAU** : l'**hydro Explore2** (recharge nappes, débits, étiages) est sur le **Dataverse Recherche Data Gouv**, **API ouverte sans compte** → connecteur automatique possible (voir tableau ci-dessus). C'est la première source climat *sans* dépôt manuel.

**Conséquence architecture.** La couche d'ingestion (§11) comporte, par source, un connecteur : automatique pour les sources scriptables, « dépôt manuel d'un jeu figé » pour DRIAS. Cela isole proprement le seul maillon non automatisable sans bloquer le reste.

### A.2 Pivot commun

La plupart des sources s'indexent par **code commune INSEE / code département**. C'est le pivot naturel : il sert à la fois de clé de requête (Hub'eau, Géorisques, BDNB) et de **clé de partition** pour le traitement par département (§11).

### A.3 Amorçage (Phase 0)

- **Grille** : carreaux INSEE 200 m (Shapefile national, INSEE/data.gouv) + Admin Express (IGN) pour le découpage départemental.
- **Un indicateur chaleur** : un indicateur de forte chaleur du jeu **TRACC-2023** (DRIAS, accès simplifié NetCDF) à +2,7 °C — téléchargé une fois, déposé en `raw/drias/`.
- **Une sensibilité native** : part des 75+ (Filosofi, déjà au carreau).

De quoi faire tourner le tuyau bout-en-bout sans dépendre d'aucune brique lourde (ni LST, ni API à quota).
