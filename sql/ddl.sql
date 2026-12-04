-- Schéma servi PostGIS = miroir de `vulnerabilite_resultat` pour Martin/MVT. Idempotent.
-- PostGIS ne calcule pas l'indice (crunch = DuckDB/Parquet, docs/PROJECT.md §11) : il sert.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS vulnclim;

-- Table carreau 200 m (grain fin). Colonnes = table servie + `dep` (partition) + `geom` (4326).
CREATE TABLE IF NOT EXISTS vulnclim.carreaux (
  carreau_id            text,
  dep                   text,
  indice_median         double precision,
  indice_p10            double precision,
  indice_p90            double precision,
  accord_inter_membres  double precision,
  sous_indice_alea         double precision,
  sous_indice_exposition   double precision,
  sous_indice_sensibilite  double precision,
  sous_indice_capacite     double precision,
  jours_chaleur         double precision,
  pop                   double precision,
  part_65plus           double precision,
  part_moins6           double precision,
  taux_pauvrete         double precision,
  part_menages_isoles   double precision,
  part_log_avant45      double precision,
  part_log_collectif    double precision,
  part_grands_menages   double precision,
  part_fam_mono         double precision,
  part_proprietaires    double precision,
  part_log_social       double precision,
  part_log_45_70        double precision,
  part_dpe_fg           double precision,
  part_vegetal          double precision,
  part_impermeable      double precision,
  part_arboree          double precision,
  part_eau              double precision,
  dens_etab_fragile     double precision,
  part_80plus           double precision,
  niveau_vie_moyen      double precision,
  surf_par_personne     double precision,
  part_maisons          double precision,
  recharge_estivale     double precision,
  flag_impute           boolean,
  geom                  geometry(Geometry, 4326)
);

-- Index de service : GiST spatial (requêtes par tuile) + btree sur la clé de partition.
CREATE INDEX IF NOT EXISTS carreaux_geom_gist ON vulnclim.carreaux USING gist (geom);
CREATE INDEX IF NOT EXISTS carreaux_dep_btree ON vulnclim.carreaux (dep);

-- Niveaux agrégés (LOD) : mêmes indicateurs, servis par bandes de zoom (cf. sql/tiles.sql).
-- Indice = valeur INDICATIVE recomposée par niveau (moyennes pondérées pop, cf. src/aggregate).
CREATE TABLE IF NOT EXISTS vulnclim.regions (
  code text, nom text,
  pop double precision, jours_chaleur double precision,
  part_65plus double precision, part_moins6 double precision,
  taux_pauvrete double precision, part_menages_isoles double precision,
  part_log_avant45 double precision, part_dpe_fg double precision,
  part_log_collectif double precision, part_grands_menages double precision, part_fam_mono double precision, part_proprietaires double precision, part_log_social double precision, part_log_45_70 double precision,
  part_vegetal double precision, part_impermeable double precision,
  part_arboree double precision, part_eau double precision, dens_etab_fragile double precision,
  part_80plus double precision, niveau_vie_moyen double precision, surf_par_personne double precision, part_maisons double precision,
  recharge_estivale double precision,
  indice_median double precision,
  sous_indice_alea double precision, sous_indice_exposition double precision,
  sous_indice_sensibilite double precision, sous_indice_capacite double precision,
  geom geometry(Geometry, 4326)
);
CREATE TABLE IF NOT EXISTS vulnclim.departements (LIKE vulnclim.regions INCLUDING ALL);
CREATE TABLE IF NOT EXISTS vulnclim.communes (
  LIKE vulnclim.regions INCLUDING ALL, dep text
);
CREATE TABLE IF NOT EXISTS vulnclim.iris (
  LIKE vulnclim.regions INCLUDING ALL, dep text
);

CREATE INDEX IF NOT EXISTS regions_geom_gist      ON vulnclim.regions      USING gist (geom);
CREATE INDEX IF NOT EXISTS departements_geom_gist ON vulnclim.departements USING gist (geom);
CREATE INDEX IF NOT EXISTS communes_geom_gist     ON vulnclim.communes     USING gist (geom);
CREATE INDEX IF NOT EXISTS iris_geom_gist         ON vulnclim.iris         USING gist (geom);
