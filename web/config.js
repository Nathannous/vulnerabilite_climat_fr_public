// Configuration runtime du front (injectée par le déploiement, surchargée par overlay Kustomize).
// Le front lit les PMTiles directement depuis MinIO (requêtes HTTP range) : `tilesBaseUrl` pointe
// sur le préfixe S3 de l'environnement. Valeurs par défaut = recette (re7).
window.VULNCLIM_CONFIG = {
  tilesBaseUrl: "https://minio.lab.sspcloud.fr/nathannoug/vulnclim/re7/tiles",
  // Serveur Martin (MVT live, LOD serveur). Si renseigné → source vecteur Martin ; sinon → PMTiles
  // statiques (fallback offline). Ex. local : "http://localhost:3000".
  martinBaseUrl: "",
  horizon: "2.7",
  env: "re7",
};
