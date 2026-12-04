"""Accès S3 (MinIO Onyxia) — la **base de vérité des données** du projet.

L'environnement local (`data/`) est **jetable** : les données persistent sur S3 sous le préfixe
projet `s3://nathannoug/vulnclim/`. Les connecteurs lisent S3 **en priorité** et n'attaquent la
source publique qu'en dernier recours.

**Double backend** (sélection à l'exécution) :
- **local / datalab** → client `mc` (alias `s3`, creds via `MC_HOST_s3`) ;
- **en cluster K8s** (pas de `mc` dans l'image) → **boto3** avec les creds AWS du Secret
  `vulnclim-s3` (`AWS_S3_ENDPOINT`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, session token).

*Best-effort* : si aucun backend n'est utilisable (ni `mc`, ni creds AWS), chaque appel renvoie
`False` sans lever — le pipeline reste fonctionnel hors S3 (CI, tests). Aucun secret ici.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

# Racine projet en URL `s3://` (base de vérité). Forme alias `mc` dérivée pour le backend local.
S3_URL = os.environ.get("VULNCLIM_S3_URL", "s3://nathannoug/vulnclim")
S3_BASE = "s3/" + S3_URL.split("://", 1)[1]


def _parse(url: str) -> tuple[str, str]:
    """`s3://bucket/a/b` → (`bucket`, `a/b`)."""
    rest = url.split("://", 1)[1]
    bucket, _, key = rest.partition("/")
    return bucket, key


def _mc_ready() -> bool:
    if shutil.which("mc") is None:
        return False
    return "MC_HOST_s3" in os.environ or Path.home().joinpath(".mc/config.json").exists()


def _aws_ready() -> bool:
    if not (os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_S3_ENDPOINT")):
        return False
    try:
        import boto3  # noqa: F401
    except ImportError:
        return False
    return True


def available() -> bool:
    """Vrai si un backend S3 (mc **ou** boto3) est utilisable."""
    return _mc_ready() or _aws_ready()


def _endpoint_url() -> str:
    """Endpoint MinIO normalisé : Onyxia fournit `AWS_S3_ENDPOINT` **sans** scheme (`minio…`),
    or boto3 exige `https://…`."""
    ep = os.environ["AWS_S3_ENDPOINT"]
    return ep if "://" in ep else f"https://{ep}"


def _client():
    import boto3
    from botocore.config import Config

    # MinIO exige le **path-style** (bucket dans le chemin, pas en sous-domaine) — cf. l'env
    # Onyxia `AWS_PATH_STYLE_ACCESS`. Sans ça boto3 tente `bucket.minio…` (virtual-host) → échec.
    return boto3.client(
        "s3",
        endpoint_url=_endpoint_url(),
        config=Config(s3={"addressing_style": "path"}),
    )


def _mc(args: list[str]) -> bool:
    try:
        subprocess.run(["mc", *args], check=True, capture_output=True, text=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def pull(remote_rel: str, local_path: Path) -> bool:
    """Copie `S3_URL/remote_rel` → `local_path` (best-effort). Vrai si le fichier est récupéré."""
    local_path = Path(local_path)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    if _mc_ready():
        return _mc(["cp", f"{S3_BASE}/{remote_rel}", str(local_path)]) and local_path.exists()
    if _aws_ready():
        bucket, key = _parse(f"{S3_URL}/{remote_rel}")
        try:
            _client().download_file(bucket, key, str(local_path))
            return local_path.exists()
        except Exception:
            return False
    return False


def push(local_path: Path, remote_rel: str) -> bool:
    """Copie `local_path` → `S3_URL/remote_rel` (best-effort). Alimente la base de vérité S3."""
    return push_to(local_path, f"{S3_URL}/{remote_rel}")


def push_to(local_path: Path, s3_url: str) -> bool:
    """Copie `local_path` → une URL `s3://…` absolue (best-effort). Sortie vers un préfixe d'env."""
    if not Path(local_path).exists():
        return False
    if _mc_ready():
        return _mc(["cp", str(local_path), s3_url.replace("s3://", "s3/", 1)])
    if _aws_ready():
        bucket, key = _parse(s3_url)
        try:
            _client().upload_file(str(local_path), bucket, key)
            return True
        except Exception:
            return False
    return False


def mirror_down(remote_rel: str, local_dir: Path) -> bool:
    """Miroir `S3_URL/remote_rel` → `local_dir` (best-effort) — rapatrie un dépôt/dossier."""
    local_dir = Path(local_dir)
    local_dir.mkdir(parents=True, exist_ok=True)
    if _mc_ready():
        return _mc(["mirror", "--overwrite", f"{S3_BASE}/{remote_rel}", str(local_dir)])
    if _aws_ready():
        bucket, prefix = _parse(f"{S3_URL}/{remote_rel}")
        prefix = prefix.rstrip("/") + "/"
        try:
            cli = _client()
            pages = cli.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
            for page in pages:
                for obj in page.get("Contents", []):
                    rel = obj["Key"][len(prefix) :]
                    if not rel:
                        continue
                    dest = local_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    cli.download_file(bucket, obj["Key"], str(dest))
            return True
        except Exception:
            return False
    return False


def mirror_up(local_dir: Path, remote_rel: str) -> bool:
    """Miroir `local_dir` → `S3_URL/remote_rel` (best-effort) — pousse un interim partitionné."""
    return mirror_up_to(local_dir, f"{S3_URL}/{remote_rel}")


def mirror_up_to(local_dir: Path, s3_url: str) -> bool:
    """Miroir `local_dir` → une URL `s3://…` absolue (best-effort)."""
    local_dir = Path(local_dir)
    if not local_dir.exists():
        return False
    if _mc_ready():
        return _mc(["mirror", "--overwrite", str(local_dir), s3_url.replace("s3://", "s3/", 1)])
    if _aws_ready():
        bucket, prefix = _parse(s3_url)
        prefix = prefix.rstrip("/") + "/"
        try:
            cli = _client()
            for f in local_dir.rglob("*"):
                if f.is_file():
                    cli.upload_file(str(f), bucket, prefix + str(f.relative_to(local_dir)))
            return True
        except Exception:
            return False
    return False
