# Analyse de sensibilité aux pondérations de l'indice

*Livrable Phase 2 (docs/PROJECT.md §10.1, règle 7). Reproductible :*
`uv run python -m analysis.weight_sensitivity -n 300 --json out.json`

## Question

La pondération de l'indice est un **choix normatif** (config/weights.yaml). On teste si le
**classement des carreaux les plus vulnérables** — la cible d'action — **résiste** à ce choix, ou
s'il bascule au moindre poids (ce qui serait de la fausse précision).

## Méthode

On rejoue la **vraie composition** de l'indice (`index.build.compute_member_index`, vérifié
identique par test) avec des jeux de poids **perturbés**, sur les **2 287 884 carreaux** nationaux
(normalisation min-max nationale, pour un classement unique comparable). Deux mesures vs la
référence (`config/weights.yaml`) :

- **ρ de Spearman** entre indices — corrélation des rangs (1 = classement identique) ;
- **Jaccard du décile haut** — part des 10 % les plus vulnérables **communs** (stabilité de la cible).

Quatre régimes : poids de **bloc** (Monte-Carlo simplexe = n'importe quelle pondération / local =
±autour de la référence), poids **intra-bloc** (Monte-Carlo), **retrait d'un indicateur**, **poids
égaux**.

## Résultats (n = 300 tirages)

| Perturbation | ρ médian | ρ pire (P05) | Jaccard décile médian | Jaccard pire |
|---|---|---|---|---|
| Poids de **bloc** — n'importe lesquels | 0,848 | 0,679 | **0,57** | 0,20 |
| Poids de **bloc** — ±autour de la réf. | 0,986 | 0,928 | 0,82 | 0,49 |
| Poids **intra-bloc** — n'importe lesquels | 0,940 | 0,866 | 0,72 | 0,36 |
| **Poids égaux** (vs référence) | 0,989 | — | 0,86 | — |

**Indicateurs les plus influents** (retrait → plus forte baisse de ρ) :
`part_arboree` (ρ=0,949) > `part_proprietaires` (0,981) ≈ `part_impermeable` (0,981) >
`part_dpe_fg` (0,986) > `part_65plus` (0,989). **Sans influence** (ρ≈1,000) : `population`,
`dens_etab_fragile`, `part_log_social`.

## Lecture

1. **L'indice est raisonnablement robuste au voisinage de la référence.** Poids égaux vs référence :
   ρ=0,989, 86 % du décile haut commun. Les perturbations locales gardent 82 % de la cible. La
   pondération de référence n'est pas un point singulier — c'est rassurant.

2. **Mais la répartition entre les 4 blocs est le levier dominant.** Sous une pondération de bloc
   *quelconque*, le décile des plus vulnérables ne partage plus que **57 % (médiane)** avec la
   référence, jusqu'à **20 %** dans le pire cas. → **Le choix aléa / exposition / sensibilité /
   capacité est LA décision normative à assumer et documenter** ; il pèse bien plus que les poids
   fins à l'intérieur d'un bloc.

3. **La capacité (surtout le couvert arboré) discrimine le plus.** `part_arboree` est l'indicateur
   le plus influent : le retirer déplace le plus le classement. Cohérent avec la physique (l'ombre
   arborée est le premier facteur de rafraîchissement) — mais à garder à l'œil dans l'analyse de
   corrélation (arboré ⊂ végétal, cf. weights.yaml).

4. **L'exposition ne discrimine quasi pas le classement.** Retirer `population` **ou**
   `dens_etab_fragile` ne change rien (ρ≈1,000) : la population est écrasée par la normalisation
   min-max (très asymétrique), et les établissements fragiles sont trop rares (~0,5 % de carreaux
   non nuls) pour bouger un classement global. → **`dens_etab_fragile` vaut mieux comme couche/flag
   autonome** (repérer les carreaux à EHPAD) **que noyé dans l'indice composite** ; à rediscuter la
   place du bloc exposition.

## Suites suggérées

- **Documenter et défendre les poids de bloc** (levier n°1) ; envisager de les sortir de l'égalité
  0,25 seulement avec une justification explicite.
- **Sortir `dens_etab_fragile` de l'indice composite** et le garder en flag/couche d'alerte.
- Rejouer l'analyse **une fois les 17 membres** en place (l'aléa gagnera en poids effectif via sa
  vraie dispersion).
