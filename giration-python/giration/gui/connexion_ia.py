"""Connecter Giration à une IA (MCP) : un texte à copier puis coller dans l'IA de son choix (modèle : IngeTrazo).

Le serveur MCP est ``giration-mcp.exe``, posé à côté de ``Giration.exe`` ; depuis les sources, c'est
``python -m giration.serveur_mcp``. Le texte donne la commande avec son chemin absolu, la ligne de Claude Code et
d'Antigravity, et le bloc ``mcpServers`` que prennent Claude Desktop et les autres clients.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .. import __version__

NOM = "giration"


def commande_mcp(gele: Optional[bool] = None, executable: Optional[str] = None) -> list[str]:
    """Commande qu'un client MCP doit lancer : l'exe à côté de Giration.exe, ou le module depuis les sources."""
    gele = bool(getattr(sys, "frozen", False)) if gele is None else gele
    executable = executable or sys.executable
    if gele:
        return [str(Path(executable).with_name("giration-mcp.exe"))]
    return [executable, "-m", "giration.serveur_mcp"]


def texte_connexion(commande: Optional[list[str]] = None) -> str:
    """Message prêt à coller dans n'importe quelle IA (ou à suivre soi-même)."""
    cmd = commande or commande_mcp()
    ligne = subprocess.list2cmdline(cmd)
    bloc = json.dumps({"mcpServers": {NOM: {"command": cmd[0], "args": cmd[1:]}}}, indent=2, ensure_ascii=False)
    return (
        f"Ajoute le serveur MCP local « {NOM} » (Giration {__version__}, épures de giration des véhicules, portage "
        "Python du logiciel du CERTU / CEREMA). C’est un serveur en stdio, sans réseau ni clé :\n"
        f"    commande : {ligne}\n\n"
        "Selon l’outil :\n"
        f"- Claude Code (dans un terminal) : claude mcp add {NOM} -- {ligne}\n"
        f"- Antigravity CLI (dans un terminal) : agy mcp add {NOM} -- {ligne}\n"
        "- Claude Desktop : Paramètres → Application de bureau → Serveurs MCP locaux → Modifier la configuration ; "
        "ajouter le bloc ci-dessous dans « mcpServers », enregistrer, puis redémarrer Claude Desktop.\n"
        "- Antigravity, Cursor, VS Code, Windsurf… : le même bloc dans leur configuration MCP.\n\n"
        f"{bloc}\n\n"
        "Pour vérifier, appelle l’outil a_propos du serveur giration. Ensuite : vehicules, calculer_trace, "
        "lire_plan_dxf et controler_trajet_sur_plan (plan DXF du projet en Lambert-93 ou CC)."
    )


def dialogue(parent) -> None:
    """Fenêtre « Connecter une IA (MCP) » : le texte, un bouton Copier pour mon IA, un bouton Fermer."""
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QPushButton,
                                   QVBoxLayout)
    cmd = commande_mcp()
    texte = texte_connexion(cmd)
    dlg = QDialog(parent)
    dlg.setWindowTitle("Connecter une IA (MCP)")
    dlg.resize(760, 520)
    lay = QVBoxLayout(dlg)
    intro = QLabel("Copiez ce texte et collez-le dans l’IA de votre choix (Claude, Antigravity, Cursor…) : elle "
                   "ajoute elle-même le serveur MCP de Giration. Vous pouvez aussi suivre les indications.")
    intro.setWordWrap(True)
    lay.addWidget(intro)
    if getattr(sys, "frozen", False) and not Path(cmd[0]).exists():
        manque = QLabel(f"<b>giration-mcp.exe est introuvable</b> à côté de Giration.exe ({Path(cmd[0]).parent}) : "
                        "copiez-le dans ce dossier.")
        manque.setWordWrap(True)
        lay.addWidget(manque)
    zone = QPlainTextEdit(texte)
    zone.setReadOnly(True)
    zone.setFont(QFont("Consolas", 9))
    lay.addWidget(zone, 1)
    note = QLabel("Le chemin doit rester valable : si vous déplacez Giration, recopiez ce texte dans votre IA.")
    note.setWordWrap(True)
    lay.addWidget(note)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.button(QDialogButtonBox.Close).setText("Fermer")
    copier = QPushButton("Copier pour mon IA")
    copier.setDefault(True)
    bb.addButton(copier, QDialogButtonBox.ActionRole)

    def _copier():
        QGuiApplication.clipboard().setText(texte)
        copier.setText("Copié ✓")
    copier.clicked.connect(_copier)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.copier = copier                                       # pour les tests
    dlg.zone = zone
    parent._dialogue_ia = dlg
    dlg.exec()
