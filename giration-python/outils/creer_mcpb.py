"""Assemble giration.mcpb (extension MCP installable d'un double-clic dans Claude Desktop).

Utilisation : python outils/creer_mcpb.py dist/giration-mcp.exe dist/giration.mcpb
"""
import json
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from giration import __version__                      # noqa: E402
from giration.serveur_mcp.outils import OUTILS         # noqa: E402
from giration.serveur_mcp.serveur import LOGICIEL      # noqa: E402


def _titre(f) -> str:
    """Première phrase de la docstring d'un outil."""
    doc = " ".join((f.__doc__ or f.__name__).split())
    return doc.split(". ")[0].rstrip(".") + "."


def manifeste() -> dict:
    return {
        "manifest_version": "0.3",
        "name": "giration",
        "display_name": "Giration — épures de giration",
        "version": __version__,
        "description": LOGICIEL.description,
        "long_description": LOGICIEL.instructions,
        "author": {"name": "YannFR81 — portage Python de Giration", "url": LOGICIEL.depot},
        "homepage": LOGICIEL.depot,
        "repository": {"type": "git", "url": LOGICIEL.depot},
        "license": "GPL-3.0-or-later",
        "keywords": ["giration", "épure", "véhicule", "carrefour", "DXF", "COVADIS", "CEREMA", "voirie"],
        "server": {"type": "binary", "entry_point": "server/giration-mcp.exe",
                   "mcp_config": {"command": "${__dirname}/server/giration-mcp.exe", "args": [], "env": {}}},
        "tools": [{"name": "a_propos", "description": "Logiciel, version, origine CEREMA et version du socle MCP."}]
                 + [{"name": f.__name__, "description": _titre(f)} for f in OUTILS],
        "tools_generated": False,
        "compatibility": {"platforms": ["win32"]},
    }


def main(exe: str, sortie: str) -> None:
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifeste(), ensure_ascii=False, indent=2))
        z.write(exe, "server/giration-mcp.exe")
        z.write(RACINE / "LICENSE", "LICENSE")
    print(f"{sortie} créé")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
