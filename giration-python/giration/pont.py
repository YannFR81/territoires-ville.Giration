"""Pont entre une IA et la fenêtre de Giration ouverte (pilotage direct, comme IngeTrazo) — partie sans Qt.

Giration ouvert écoute sur la boucle locale (127.0.0.1, port libre) et s'annonce par un petit fichier
``<pid>-<port>.json`` (port, jeton secret) dans le dossier du pont. Le serveur MCP (``serveur_mcp/fenetre.py``) lit
l'annonce et envoie une requête JSON par ligne : ``{"jeton", "outil", "args"}`` ; la réponse est
``{"ok": true, "resultat": …}`` ou ``{"ok": false, "erreur": "…"}``.

Le jeton, lisible seulement par l'utilisateur dans son dossier, écarte toute autre origine : une page web qui viserait
le port ne le connaît pas, et sa requête HTTP n'est pas du JSON (connexion fermée sans rien exécuter).

Dossier du pont : ``GIRATION_PONT_DOSSIER``, sinon %LOCALAPPDATA%\\Giration\\pont (Windows) ou
~/.local/state/giration/pont.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Optional

DELAI_APPEL = 90.0          # s : import d'un gros plan DXF


class PasDeFenetre(RuntimeError):
    """Aucune fenêtre de Giration n'écoute."""


def dossier_pont() -> Path:
    d = os.environ.get("GIRATION_PONT_DOSSIER")
    if d:
        return Path(d)
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Giration" / "pont"
    return Path.home() / ".local" / "state" / "giration" / "pont"


def ecrire_annonce(port: int, jeton: str, version: str = "") -> Path:
    d = dossier_pont()
    d.mkdir(parents=True, exist_ok=True)
    chemin = d / f"{os.getpid()}-{port}.json"
    tmp = chemin.with_suffix(".tmp")
    tmp.write_text(json.dumps({"port": port, "jeton": jeton, "pid": os.getpid(), "version": version,
                               "debut": time.time()}), encoding="utf-8")
    os.replace(tmp, chemin)
    return chemin


def effacer_annonce(chemin: Optional[Path]) -> None:
    if chemin is not None:
        try:
            chemin.unlink()
        except OSError:
            pass


def annonces() -> list[dict]:
    """Annonces lisibles, la plus récente d'abord (chemin dans « fichier »)."""
    d = dossier_pont()
    sortie = []
    for p in d.glob("*.json") if d.is_dir() else []:
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
            int(a["port"])
            str(a["jeton"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        a["fichier"] = p
        sortie.append(a)
    return sorted(sortie, key=lambda a: a.get("debut") or 0, reverse=True)


def _echanger(port: int, requete: dict, delai: float) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
        s.settimeout(delai)
        s.sendall(json.dumps(requete, ensure_ascii=False).encode("utf-8") + b"\n")
        tampon = b""
        while b"\n" not in tampon:
            morceau = s.recv(65536)
            if not morceau:
                raise ConnectionError("connexion fermée par Giration")
            tampon += morceau
    return json.loads(tampon.split(b"\n", 1)[0])


def appeler(outil: str, args: Optional[dict] = None, delai: float = DELAI_APPEL):
    """Appelle un outil de la fenêtre ouverte (la plus récente). Lève ``PasDeFenetre`` si aucune n'écoute,
    ``ValueError`` (message en français) si la fenêtre refuse."""
    for a in annonces():
        try:
            r = _echanger(int(a["port"]), {"jeton": a["jeton"], "outil": outil, "args": args or {}}, delai)
        except (ConnectionRefusedError, socket.timeout, TimeoutError) as exc:
            if isinstance(exc, ConnectionRefusedError):
                effacer_annonce(a["fichier"])          # fenêtre fermée sans avoir pu effacer son annonce
                continue
            raise ValueError(f"Giration ne répond pas (outil « {outil} ») : une fenêtre de dialogue est peut-être "
                             "ouverte ; fermez-la puis réessayez.") from exc
        except (OSError, ValueError):                  # connexion coupée ou réponse illisible : fenêtre suivante
            continue
        if r.get("ok"):
            return r.get("resultat")
        raise ValueError(r.get("erreur") or "refusé par Giration")
    raise PasDeFenetre("Ouvrez Giration (Giration.exe) sur cet ordinateur : aucune fenêtre n’écoute l’IA. Le pilotage "
                       "doit être autorisé (menu ? > Autoriser le pilotage par une IA, coché par défaut).")
