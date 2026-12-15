"""Connecter Giration à une IA (MCP) : un texte à copier puis coller dans l'IA de son choix (modèle : IngeTrazo).

Le serveur MCP est ``giration-mcp.exe`` (un seul fichier), livré à côté de ``Giration.exe`` ; depuis les sources,
c'est ``python -m giration.serveur_mcp``. Le texte donne la commande avec son chemin absolu, la ligne de Claude Code
et d'Antigravity, et le bloc ``mcpServers`` que prennent Claude Desktop et les autres clients.

Dossier du connecteur : le dossier de Giration change ou est remplacé à chaque version, et l'exe y est verrouillé
dès qu'une IA l'a lancé. On peut donc copier ``giration-mcp.exe`` dans un dossier fixe, choisi une fois et retenu
dans les réglages : le chemin donné aux IA ne change plus, « Mettre à jour le connecteur » y recopie l'exe de la
version courante. Par défaut, ce dossier est C:\\Outils\\Giration (choix de YannFR81) ; le connecteur y est copié au
premier « Copier pour mon IA », et le dossier choisi par l'utilisateur est retenu.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .. import __version__

NOM = "giration"
EXE = "giration-mcp.exe"
CLE_DOSSIER = "mcp/dossier"


class ConnecteurOccupe(OSError):
    """L'exe du dossier choisi est en cours d'utilisation (une IA l'a lancé) : il ne peut pas être remplacé."""


def commande_mcp(gele: Optional[bool] = None, executable: Optional[str] = None,
                 dossier: Optional[str] = None) -> list[str]:
    """Commande qu'un client MCP doit lancer : l'exe du dossier du connecteur s'il est choisi, sinon celui posé à
    côté de Giration.exe ; depuis les sources, le module."""
    gele = bool(getattr(sys, "frozen", False)) if gele is None else gele
    executable = executable or sys.executable
    if not gele:
        return [executable, "-m", "giration.serveur_mcp"]
    if dossier:
        return [str(Path(dossier) / EXE)]
    return [str(Path(executable).with_name(EXE))]


def exe_livre(executable: Optional[str] = None) -> Path:
    """giration-mcp.exe livré avec cette version de Giration (à côté de Giration.exe)."""
    return Path(executable or sys.executable).with_name(EXE)


def _empreinte(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def a_jour(source: Path, dossier: Path) -> bool:
    """Vrai si le dossier contient déjà le même exe que la version courante."""
    cible = Path(dossier) / EXE
    return cible.is_file() and cible.stat().st_size == source.stat().st_size and _empreinte(cible) == _empreinte(source)


def installer_connecteur(source: Path, dossier: Path) -> Path:
    """Copie ``source`` en ``dossier/giration-mcp.exe`` sans jamais laisser de fichier à moitié copié : copie dans
    un fichier temporaire du même dossier, puis remplacement d'un coup. Si l'exe en place est utilisé par une IA,
    lève ``ConnecteurOccupe`` et le laisse intact."""
    source, dossier = Path(source), Path(dossier)
    if not source.is_file():
        raise FileNotFoundError(f"{EXE} introuvable : {source}")
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / EXE
    if cible.resolve() == source.resolve():
        return cible
    tmp = dossier / (EXE + ".copie")
    try:
        shutil.copy2(source, tmp)
        os.replace(tmp, cible)
    except PermissionError as e:
        raise ConnecteurOccupe(f"{cible} est en cours d’utilisation : quittez Claude Desktop (ou l’IA qui utilise "
                               "Giration), puis recommencez.") from e
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return cible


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
        f"- Antigravity : exécute toi-même dans le terminal « agy mcp add {NOM} -- {ligne} » (c’est cette commande "
        f"qui active le serveur ; modifier seulement mcp_config.json ne suffit pas), puis vérifie avec « agy mcp "
        f"list » que {NOM} est « enabled ».\n"
        "- Claude Desktop : Paramètres → Application de bureau → Serveurs MCP locaux → Modifier la configuration ; "
        "ajouter le bloc ci-dessous dans « mcpServers », enregistrer, puis redémarrer Claude Desktop.\n"
        "- Cursor, VS Code, Windsurf… : le même bloc dans leur configuration MCP.\n\n"
        f"{bloc}\n\n"
        "La liste des serveurs MCP d’une conversation est fixée à son ouverture : une fois le serveur ajouté, "
        "dis-moi d’ouvrir une NOUVELLE conversation pour le tester. Dans cette nouvelle conversation, appelle "
        f"l’outil a_propos du serveur {NOM}, puis vehicules, calculer_trace, lire_plan_dxf et "
        "controler_trajet_sur_plan (plan DXF du projet en Lambert-93 ou CC)."
    )


def dossier_propose() -> str:
    """Dossier du connecteur par défaut : C:\\Outils\\Giration sous Windows (choix de YannFR81)."""
    if sys.platform.startswith("win"):
        return r"C:\Outils\Giration"
    return str(Path.home() / "Outils" / "Giration")


def dialogue(parent) -> None:
    """Fenêtre « Connecter une IA (MCP) » : dossier du connecteur (Choisir…, Mettre à jour), le texte, un bouton
    Copier pour mon IA, un bouton Fermer."""
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                                   QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)
    reglages = getattr(parent, "reglages", None)
    if reglages is None:
        reglages = QSettings()
    gele = bool(getattr(sys, "frozen", False))
    source = exe_livre()
    retenu = reglages.value(CLE_DOSSIER, None)        # None : jamais choisi ; "" : dossier de Giration choisi
    if retenu is None:
        retenu = dossier_propose() if gele else ""
    etat = {"dossier": str(retenu or "")}

    dlg = QDialog(parent)
    dlg.setWindowTitle("Connecter une IA (MCP)")
    dlg.resize(780, 580)
    lay = QVBoxLayout(dlg)
    intro = QLabel("Copiez ce texte et collez-le dans l’IA de votre choix (Claude, Antigravity, Cursor…) : elle "
                   "ajoute elle-même le serveur MCP de Giration. Vous pouvez aussi suivre les indications.")
    intro.setWordWrap(True)
    lay.addWidget(intro)

    ligne = QHBoxLayout()
    ligne.addWidget(QLabel("Dossier du connecteur :"))
    champ = QLineEdit()
    champ.setToolTip("Collez ou tapez le dossier, puis Entrée ; ou « Choisir… »")
    choisir = QPushButton("Choisir…")
    choisir.setToolTip("Copier giration-mcp.exe dans un dossier fixe : le chemin donné à votre IA reste valable "
                       "d’une version de Giration à l’autre")
    maj = QPushButton("Mettre à jour le connecteur")
    maj.setToolTip("Recopier dans ce dossier le giration-mcp.exe de cette version de Giration")
    ligne.addWidget(champ, 1)
    ligne.addWidget(choisir)
    ligne.addWidget(maj)
    lay.addLayout(ligne)

    zone = QPlainTextEdit()
    zone.setReadOnly(True)
    zone.setFont(QFont("Consolas", 9))
    lay.addWidget(zone, 1)
    note = QLabel()
    note.setWordWrap(True)
    lay.addWidget(note)

    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.button(QDialogButtonBox.Close).setText("Fermer")
    copier = QPushButton("Copier pour mon IA")
    copier.setDefault(True)
    bb.addButton(copier, QDialogButtonBox.ActionRole)
    lay.addWidget(bb)

    def actualiser():
        d = etat["dossier"]
        cmd = commande_mcp(dossier=d or None)
        zone.setPlainText(texte_connexion(cmd))
        copier.setText("Copier pour mon IA")
        if not gele:
            champ.setText("lancé depuis les sources (python -m giration.serveur_mcp)")
            champ.setEnabled(False)
            choisir.setEnabled(False)
            maj.setEnabled(False)
            note.setText("")
            return
        champ.setText(str(Path(cmd[0]).parent))
        choisir.setEnabled(source.is_file())
        maj.setEnabled(bool(d) and source.is_file())
        maj.setText("Mettre à jour le connecteur" if d and Path(cmd[0]).is_file() else "Installer le connecteur")
        if not source.is_file():
            note.setText(f"<b>{EXE} est introuvable</b> à côté de Giration.exe ({source.parent}) : copiez-le dans "
                         "ce dossier.")
        elif not d:
            note.setText("Le connecteur est celui du dossier de Giration : si ce dossier est déplacé ou remplacé, "
                         "le chemin donné à votre IA ne vaut plus. « Choisir… » le copie dans un dossier fixe.")
        elif not Path(cmd[0]).is_file():
            note.setText("Le connecteur n’est pas encore dans ce dossier : « Copier pour mon IA » ou « Installer le "
                         "connecteur » l’y copie. « Choisir… » pour un autre dossier.")
        elif not a_jour(source, Path(d)):
            note.setText("<b>Le connecteur de ce dossier n’est pas celui de cette version</b> : « Mettre à jour le "
                         "connecteur » (votre IA garde le même chemin).")
        else:
            note.setText("Le connecteur de ce dossier est à jour.")

    def copier_vers(d: str) -> bool:
        try:
            installer_connecteur(source, Path(d))
        except ConnecteurOccupe as e:
            QMessageBox.warning(dlg, "Connecter une IA (MCP)", f"Copie impossible.\n\n{e}\n\nL’ancien connecteur "
                                "est resté en place, intact.")
            return False
        except OSError as e:
            QMessageBox.warning(dlg, "Connecter une IA (MCP)", f"Copie impossible dans {d} :\n{e}")
            return False
        return True

    def _choisir():
        depart = etat["dossier"] or dossier_propose()
        d = QFileDialog.getExistingDirectory(dlg, "Dossier du connecteur MCP de Giration", depart)
        if d:
            appliquer(d)

    def _saisi():
        d = champ.text().strip().strip('"')
        if d and Path(d).is_absolute():
            appliquer(d)
        else:
            if d:
                QMessageBox.warning(dlg, "Connecter une IA (MCP)", f"Donnez un chemin complet, par exemple "
                                    f"{dossier_propose()}.")
            actualiser()

    def appliquer(d: str):
        d = str(Path(d))
        courant = etat["dossier"] or str(source.parent)
        if Path(d) == Path(courant):
            actualiser()
            return
        cible = Path(d) / EXE
        if cible.is_file() and Path(d).resolve() != source.parent.resolve() and not a_jour(source, Path(d)):
            r = QMessageBox.question(dlg, "Connecter une IA (MCP)",
                                     f"{cible} existe déjà.\nLe remplacer par celui de Giration {__version__} ?")
            if r != QMessageBox.Yes:
                return
        if Path(d).resolve() != source.parent.resolve() and not a_jour(source, Path(d)) and not copier_vers(d):
            return
        etat["dossier"] = "" if Path(d).resolve() == source.parent.resolve() else d
        reglages.setValue(CLE_DOSSIER, etat["dossier"])
        actualiser()

    def _maj():
        if etat["dossier"] and copier_vers(etat["dossier"]):
            reglages.setValue(CLE_DOSSIER, etat["dossier"])
            actualiser()
            note.setText(f"Connecteur mis à jour (Giration {__version__}). Redémarrez votre IA pour qu’elle le "
                         "relance.")

    def _copier():
        d = etat["dossier"]
        if gele and d and source.is_file() and not a_jour(source, Path(d)):
            if not copier_vers(d):                     # le texte donnerait un chemin sans connecteur
                return
            reglages.setValue(CLE_DOSSIER, d)
            actualiser()
        QGuiApplication.clipboard().setText(zone.toPlainText())
        copier.setText("Copié ✓")

    for b in dlg.findChildren(QPushButton):            # Entrée dans la case ne déclenche aucun bouton (ni Fermer)
        b.setAutoDefault(False)
        b.setDefault(False)
    choisir.clicked.connect(_choisir)
    champ.returnPressed.connect(_saisi)
    maj.clicked.connect(_maj)
    copier.clicked.connect(_copier)
    bb.rejected.connect(dlg.reject)
    actualiser()
    dlg.copier, dlg.zone, dlg.choisir, dlg.maj, dlg.note, dlg.champ = copier, zone, choisir, maj, note, champ
    parent._dialogue_ia = dlg
    dlg.exec()
