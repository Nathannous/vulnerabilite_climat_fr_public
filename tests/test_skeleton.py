"""Test de fumée : le squelette est importable et les configs sont valides.

Ne teste pas la pertinence — juste que la plomberie tient (CLAUDE.md règle 1).
"""

from __future__ import annotations

from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parent.parent / "config"


def test_modules_importables():
    import export.tiles  # noqa: F401
    import grid.build  # noqa: F401
    import hazard.build  # noqa: F401
    import index.build  # noqa: F401
    import ingestion.drias  # noqa: F401
    import zonal.build  # noqa: F401


def test_sources_yaml_valide():
    data = yaml.safe_load((CONFIG / "sources.yaml").read_text())
    assert "sources" in data
    # DRIAS doit rester en dépôt manuel (CLAUDE.md règle 8).
    assert data["sources"]["drias_chaleur"]["acces"] == "depot_manuel"


def test_weights_blocs_somment_a_un():
    data = yaml.safe_load((CONFIG / "weights.yaml").read_text())
    assert abs(sum(data["blocs"].values()) - 1.0) < 1e-9
