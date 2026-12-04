# Contrat de déploiement — `vulnclim`

Ce document fige **ce que l'image produit expose au GitOps**, pour que la base
`onyxia_gitops` s'appuie dessus sans deviner. Il est la source de vérité du *contrat*
app → déploiement. La **méthode** GitOps (portes humaines, identités, promotion) est décrite
côté `onyxia_gitops` (whitepaper). Ici : uniquement l'interface technique de l'app.

> **Rappel de nature (révisé — pivot pilote pérenne, 2026-07).** Le **crunch reste batch**
> (DuckDB/Parquet → `vulnerabilite_resultat`) : ça, ça ne change pas. Mais on **ajoute une couche
> de service pérenne** façon Pappers : **PostGIS** (miroir servi, alimenté par `make load`) +
> **Martin** (tuiles vectorielles MVT à la volée, LOD région/dép/commune/carreau) + front MapLibre.
> Il y a donc désormais des **workloads long-running** (PostGIS, Martin). Les **PMTiles statiques**
> deviennent un **fallback offline**. PostGIS **ne calcule pas l'indice**, il le **sert**.
> Voir le plan « archi de service pérenne » et `src/serve/`, `sql/`, `martin/`, `compose.serve.yaml`.

---

## 1. Workloads

| Workload | Type K8s | Rôle | Ingress | Statut |
|---|---|---|---|---|
| **`pipeline`** | **CronJob** (`suspend: true`) | `make all DEP=.. HORIZON=..` → écrit Parquet + PMTiles sur S3 | non | **livré** (image + Makefile) |
| **`tiles-web`** | Deployment + Service + Ingress | nginx servant le bundle front MapLibre | oui | **Phase 4** (front pas encore codé) |

Détails :
- Le pipeline **tourne jusqu'à complétion** puis s'arrête. On le déclenche à la demande
  (`kubectl create job --from=cronjob/<prefix>-vulnclim-pipeline run-1`), pas en continu.
  D'où `suspend: true` dans la base : ArgoCD maintient le *manifeste*, le *déclenchement* est
  un geste opérationnel humain (cohérent avec « l'agent ne déclenche rien »).
- Les **PMTiles se servent par requêtes HTTP *range* directement depuis MinIO** ; la donnée ne
  transite pas par un pod. `tiles-web` ne sert donc que le petit bundle front (Phase 4).

---

## 2. Image

- **Registry / nom** : `ghcr.io/nathannous/vulnclim`
- **Tag** : le **SHA de commit** (immuable), posé par la CI. Jamais `latest` en déploiement.
- **Reproductibilité** : `uv.lock` figé (`uv sync --frozen`) + `tippecanoe` épinglé (voir `Dockerfile`).
- **Invocation** : `ENTRYPOINT ["make"]`, `CMD ["help"]`.
  - K8s : `args: ["all", "DEP=09", "HORIZON=2.7"]` → `make all DEP=09 HORIZON=2.7`
  - Local : `docker run img all DEP=09`

Cibles utiles comme `args` : `all` (bout-en-bout) ou une étape isolée
(`grid`, `hazard`, `indics`, `index`, `export`).

---

## 3. Paramètres par environnement

Ce qui **varie**, ce sont des **valeurs**, pas du code → overlays Kustomize.

| Paramètre | Mécanisme | `re7` | `prod` |
|---|---|---|---|
| **Périmètre** `DEP` | `args` du conteneur | échantillon (ex. `09,31,2A`) | `all` (national) |
| **Horizon** | `args` (`HORIZON=`) | `2.7` | `2.7` |
| **Préfixe S3** | env `VULNCLIM_S3_PREFIX` | `s3://nathannoug/vulnclim/re7/` | `s3://nathannoug/vulnclim/prod/` |
| **Ressources** | patch overlay | modeste | dimensionné national |
| **Tag image** | `images[].newTag` | bumpé par la CI (SHA) | posé à la **promotion** (PR humaine) |

> `dev` n'est **pas** un environnement déployé : le « dev » de l'agent, c'est la CI (voir whitepaper §4).

---

## 4. Secrets & config

- **Secrets S3** (jamais dans git) : le pipeline lit un `Secret` K8s `vulnclim-s3` via `envFrom`,
  fournissant `AWS_S3_ENDPOINT`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
  (+ `AWS_SESSION_TOKEN` si STS). Ce Secret est créé **hors git** (Vault/ExternalSecrets ou à la
  main). ⚠️ Les creds STS Onyxia **tournent (~hebdo)** → pour un CronJob non interactif, prévoir
  un **compte de service MinIO dédié à creds longues** plutôt que du STS éphémère.
- **Pondérations** (`config/weights.yaml`, règle 7) : **embarquées dans l'image**, pas en
  ConfigMap GitOps. Changer un poids = changer un artefact normatif → ça doit passer par la
  **revue de code** (porte 1), pas par une édition GitOps. Idem `config/sources.yaml`.
- **DRIAS** (règle 8) : jeu figé déposé à la main dans `data/raw/drias/` → **sur S3**, référencé
  par config, **jamais** re-téléchargé ni embarqué dans l'image.

---

## 5. Promotion re7 → prod

**Choix retenu : (a) recalcul en prod.** Prod recalcule depuis le **même DRIAS figé** (Git = source
de vérité, 100 % reproductible). La promotion consiste à porter le **tag d'image** validé de
`overlays/re7` vers `overlays/prod` (PR humaine), puis à **déclencher** le CronJob prod.

*Alternative (b), non retenue* : promouvoir les **PMTiles** re7→prod par `mc cp` d'un préfixe à
l'autre (moins cher, mais prod ≠ recalcul pur). Bascule possible en changeant la cible du job prod
(ex. un `make promote-tiles` au lieu de `make all`) — 1 ligne d'overlay. À rouvrir si le coût du
recompute national devient prohibitif.

---

## 6. Flux CI (côté app, dans mon périmètre)

`.github/workflows/ci.yml` (dans le dépôt de travail privé ; absent de la version publique) :
1. **PR** : `ruff` (lint+format) · `pytest --cov` · `gitleaks` · `trivy fs` → **porte 1 = revue humaine**.
2. **push `main`** : build + push `ghcr.io/nathannous/vulnclim:<sha>` · `trivy image` ·
   bump `images[].newTag` dans `apps/vulnclim/overlays/re7` du monorepo GitOps (identité **CI**,
   `GITOPS_TOKEN`). ArgoCD réconcilie re7 en auto.

La CI ne pousse **jamais** dans le cluster (GitOps pull). L'agent n'a **aucun** accès en écriture
au monorepo GitOps (hors bootstrap initial explicitement autorisé).

---

## 7. Limites & TODO connus (honnêteté)

- **`tiles-web` = Phase 4** : pas de front codé → pas de workload service pour l'instant. La base
  ne déploie que le CronJob `pipeline` (suspendu).
- **Non-root / PSS restricted** : le namespace Onyxia impose vraisemblablement le profil
  *restricted*. L'image actuelle tourne en root → pour **désuspendre** le CronJob, ajouter un
  `USER` non-root au Dockerfile (et régler les permissions du volume `data/`). Tant que le job est
  suspendu, non bloquant.
- **Consommation S3 dans le code** : Phase 0 pas terminée → les modules `src/**` ne lisent pas
  encore `VULNCLIM_S3_PREFIX` / les creds. Le contrat ci-dessus est la **cible** ; le câblage code
  suit la Phase 0.
