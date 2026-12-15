"""Socle commun des serveurs MCP des portages Python des logiciels du CEREMA (Giration, StructUrb, Girabase…).

COPIE IDENTIQUE DANS CHAQUE DÉPÔT : ne pas modifier ce fichier dans un logiciel. La référence est celle de Giration
(``giration/serveur_mcp/socle.py``) ; on la modifie là, on augmente ``VERSION_SOCLE``, on met à jour l'empreinte dans
``tests/test_mcp.py``, puis on recopie le fichier et l'empreinte dans les autres dépôts (voir ``docs/mcp.md``).

Structure commune d'un serveur (``<paquet>/serveur_mcp/``) :

- ``socle.py`` : ce fichier ;
- ``outils.py`` : les outils du logiciel, fonctions Python pures (sans import de ``mcp``), testables seules, qui
  rendent des dictionnaires JSON ; les erreurs prévues sont des ``ErreurOutil`` (ou ``ValueError``) au message en
  français, destiné à l'utilisateur ;
- ``serveur.py`` : la fiche ``Logiciel`` et la liste ``OUTILS`` ;
- ``__main__.py`` : ``python -m <paquet>.serveur_mcp`` lance le serveur en stdio.

Le socle ajoute à chaque serveur l'outil ``a_propos``, transforme les erreurs en messages clairs, contrôle les chemins
(un fichier d'entrée doit exister, un fichier de sortie n'est jamais écrasé sans ``ecraser=True``) et rend des
résultats sérialisables en JSON. Il ne dépend que de la bibliothèque standard ; le SDK ``mcp`` (2.x) n'est importé
qu'au lancement du serveur.
"""
from __future__ import annotations

import functools
import math
import platform
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Union

VERSION_SOCLE = "1.0.0"


class ErreurOutil(ValueError):
    """Erreur prévue, au message destiné à l'utilisateur (en français)."""


@dataclass
class Logiciel:
    nom: str                         # « Giration »
    version: str                     # « 1.4.0 »
    origine: str                     # « Giration 3.3 du CERTU / CEREMA (VB6) »
    description: str                 # une phrase : ce que fait le logiciel
    instructions: str = ""           # mode d'emploi du serveur pour l'agent (unités, systèmes de coordonnées…)
    depot: str = ""                  # dépôt GitHub du portage
    auteur: str = "YannFR81"
    complements: dict = field(default_factory=dict)   # informations propres au logiciel, rendues par a_propos


# ---------------------------------------------------------------------------------------------------- chemins
def chemin_entree(chemin: Union[str, Path], extensions: Optional[Iterable[str]] = None) -> Path:
    """Fichier d'entrée existant, d'extension attendue (« .dxf »…)."""
    if not chemin or not str(chemin).strip():
        raise ErreurOutil("Indiquez le chemin du fichier.")
    p = Path(str(chemin).strip().strip('"')).expanduser()
    if not p.is_absolute():
        raise ErreurOutil(f"Donnez un chemin absolu : « {chemin} ».")
    if not p.is_file():
        raise ErreurOutil(f"Le fichier « {p} » n’existe pas.")
    if extensions:
        ext = [e.lower() for e in extensions]
        if p.suffix.lower() not in ext:
            raise ErreurOutil(f"Le fichier « {p.name} » n’est pas d’un type attendu ({', '.join(ext)}).")
    return p


def dossier_sortie(dossier: Union[str, Path], creer: bool = True) -> Path:
    """Dossier où écrire, absolu ; créé s'il manque et si ``creer``."""
    if not dossier or not str(dossier).strip():
        raise ErreurOutil("Indiquez le dossier de sortie.")
    d = Path(str(dossier).strip().strip('"')).expanduser()
    if not d.is_absolute():
        raise ErreurOutil(f"Donnez un chemin absolu : « {dossier} ».")
    if d.exists() and not d.is_dir():
        raise ErreurOutil(f"« {d} » est un fichier, pas un dossier.")
    if not d.exists():
        if not creer:
            raise ErreurOutil(f"Le dossier « {d} » n’existe pas.")
        d.mkdir(parents=True, exist_ok=True)
    return d


def fichiers_sortie(chemins: Iterable[Union[str, Path]], ecraser: bool = False) -> list[Path]:
    """Fichiers à écrire : refusés tous ensemble si l'un existe déjà et que ``ecraser`` est faux."""
    ps = [Path(c) for c in chemins]
    existants = [p for p in ps if p.exists()]
    if existants and not ecraser:
        liste = ", ".join(f"« {p.name} »" for p in existants)
        raise ErreurOutil(f"Fichier(s) déjà présent(s) dans « {existants[0].parent} » : {liste}. Rien n’a été écrit ; "
                          "relancez avec ecraser=True pour les remplacer, ou choisissez un autre dossier.")
    return ps


# ---------------------------------------------------------------------------------------------------- résultats
def json_propre(objet: Any) -> Any:
    """Objet sérialisable en JSON : nombres numpy en float/int, infinis et NaN en None, chemins en texte."""
    if objet is None or isinstance(objet, (bool, str)):
        return objet
    if isinstance(objet, int):
        return objet
    if isinstance(objet, float):
        return objet if math.isfinite(objet) else None
    if isinstance(objet, Path):
        return str(objet)
    if isinstance(objet, dict):
        return {str(k): json_propre(v) for k, v in objet.items()}
    if isinstance(objet, (list, tuple, set)):
        return [json_propre(v) for v in objet]
    if hasattr(objet, "item") and callable(objet.item):          # scalaire numpy
        try:
            return json_propre(objet.item())
        except (TypeError, ValueError):
            pass
    if hasattr(objet, "tolist") and callable(objet.tolist):      # tableau numpy
        return json_propre(objet.tolist())
    return str(objet)


# ---------------------------------------------------------------------------------------------------- erreurs
def proteger(logiciel: Logiciel, fonction: Callable) -> Callable:
    """Outil MCP : erreurs prévues → message en français ; erreur imprévue → message court, sans trace Python."""
    from mcp.server.mcpserver.exceptions import ToolError

    @functools.wraps(fonction)
    def outil(*args, **kwargs):
        try:
            return json_propre(fonction(*args, **kwargs))
        except ToolError:
            raise
        except (ErreurOutil, ValueError, KeyError) as exc:
            message = exc.args[0] if exc.args else str(exc)
            raise ToolError(str(message)) from exc
        except OSError as exc:
            raise ToolError(f"Fichier inaccessible : {exc.filename or ''} ({exc.strerror or exc})") from exc
        except Exception as exc:
            derniere = traceback.extract_tb(exc.__traceback__)[-1]
            raise ToolError(f"Erreur interne de {logiciel.nom} ({type(exc).__name__} : {exc}, "
                            f"{Path(derniere.filename).name}:{derniere.lineno}). Signalez-la à {logiciel.auteur}.") from exc
    return outil


# ---------------------------------------------------------------------------------------------------- serveur
def a_propos(logiciel: Logiciel) -> dict:
    return json_propre({
        "logiciel": logiciel.nom, "version": logiciel.version, "origine": logiciel.origine,
        "description": logiciel.description, "auteur_du_portage": logiciel.auteur, "depot": logiciel.depot,
        "socle_mcp": VERSION_SOCLE, "python": platform.python_version(), **logiciel.complements,
    })


def creer_serveur(logiciel: Logiciel, outils: Iterable[Callable]):
    """Serveur MCP (SDK ``mcp`` 2.x) avec l'outil ``a_propos`` et les outils du logiciel (description = docstring)."""
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError as exc:                                # SDK absent ou en version 1.x
        raise SystemExit(f"Le serveur MCP de {logiciel.nom} demande le SDK « mcp » 2.x : pip install \"mcp>=2,<3\" "
                         f"({exc}).") from exc
    serveur = MCPServer(name=logiciel.nom.lower(), title=f"{logiciel.nom} {logiciel.version}",
                        description=logiciel.description, instructions=logiciel.instructions or None,
                        version=logiciel.version)

    def _a_propos() -> dict:
        return a_propos(logiciel)
    _a_propos.__name__ = "a_propos"
    _a_propos.__doc__ = (f"Logiciel servi ({logiciel.nom}), version, origine CEREMA, auteur du portage et version du "
                         "socle MCP commun.")
    serveur.tool(name="a_propos")(_a_propos)
    for f in outils:
        serveur.tool(name=f.__name__)(proteger(logiciel, f))
    return serveur


def lancer(logiciel: Logiciel, outils: Iterable[Callable]) -> None:
    """Lance le serveur en stdio (point d'entrée de ``python -m <paquet>.serveur_mcp``)."""
    creer_serveur(logiciel, outils).run("stdio")
