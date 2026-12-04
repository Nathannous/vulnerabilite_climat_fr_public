---
paths:
  - src/ingestion/**
  - config/sources.yaml
---

# Règles d'ingestion des données

Détail complet des sources et de leur accès : `docs/PROJECT.md` Annexe A.

## Deux régimes d'accès — ne pas les confondre

- **Scriptable direct** (INSEE, IGN Géoplateforme, Géorisques, Hub'eau, BDNB open,
  BDIFF, Gaspar, érosion côtière, InfoTerre, Corine, FINESS, LCZ Cerema) :
  écrire un connecteur automatique et idempotent.
- **Compte + commande manuelle** (DRIAS, DRIAS-Eau) et **clé API satellite** (LST, NDVI) :
  ne pas automatiser l'obtention.

## DRIAS / DRIAS-Eau : dépôt manuel obligatoire

- NE PAS tenter de télécharger DRIAS par script : accès par **compte personnel** et
  **formulaire de commande**, pas d'API REST publique.
- Le pipeline **lit un jeu figé** déposé à la main dans `data/raw/drias/`
  (jeu **TRACC-2023**, 17 membres, NetCDF). Le connecteur DRIAS valide la présence et le
  millésime du dépôt, il ne le récupère pas.

## S3 = base de vérité des données (local jetable)

L'environnement local (`data/`) **peut être détruit à tout moment**. La donnée persiste sur le
**S3 MinIO** sous le préfixe projet **`s3://nathannoug/vulnclim/{raw,interim,processed}/`**
(sur Onyxia on ne peut pas créer de bucket top-level : le « bucket projet » est ce préfixe dans
le namespace perso `nathannoug`).

- **Lire S3 d'abord.** Un connecteur résout un brut dans l'ordre : local présent → S3 →
  source officielle (INSEE/IGN/…). Après un téléchargement officiel, **repousser le brut sur S3**.
- Utiliser le helper `src/ingestion/storage.py` (`pull` / `push` / `mirror_up`), *best-effort* :
  hors datalab (CI, tests) il devient un no-op, le pipeline reste fonctionnel.
- **Credentials STS** via l'environnement (`MC_HOST_s3`, `AWS_*`) — jamais en dur, jamais committés.
- Le dépôt manuel **DRIAS** se dépose aussi sur `vulnclim/raw/drias/` (règle 8 inchangée).

## Conventions communes à tout connecteur

- **Pivot** : indexer par **code commune INSEE / code département** (clé de requête ET de partition).
- **Idempotence** : relancer un connecteur ne doit rien casser ni dupliquer.
- **Millésime** : journaliser la version/date de la source consommée.
- **Sortie** : écrire en `data/interim/`, en **Parquet partitionné par département** ; la sortie
  persistée fait autorité sur S3 (`vulnclim/interim/`), pas le disque local.
- **Licences** : rester sur les jeux **open** (BDNB : sous-ensemble open, pas d'« ayant-droit »).
- **Secret statistique** : conserver l'indicatrice d'imputation Filosofi (carreaux < 11 ménages).
- **Pas de secrets** dans le dépôt : clés d'API satellite via variables d'environnement.

## IGN

- Portail : `cartes.gouv.fr` / Géoplateforme (l'ancien `geoservices.ign.fr` ferme le 26/03/2026).
- Flux OGC : `data.geopf.fr` (WFS/WMS/WMTS/TMS) ; ou API de téléchargement Atom (≤ 10 req/s).
- Produits : BD TOPO, RGE ALTI, OCS GE, RPG, BD Forêt, Admin Express (découpage départemental).
