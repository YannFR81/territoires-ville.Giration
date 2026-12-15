"""? > Connecter une IA (MCP) : commande, texte à coller, fenêtre avec bouton Copier."""
import json
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from giration.gui.connexion_ia import commande_mcp, texte_connexion  # noqa: E402


def test_commande_exe_et_sources():
    assert commande_mcp(gele=True, executable=r"C:\Programmes\Giration\Giration.exe") == \
        [r"C:\Programmes\Giration\giration-mcp.exe"]
    assert commande_mcp(gele=False, executable=r"C:\py\python.exe") == [r"C:\py\python.exe", "-m", "giration.serveur_mcp"]


def test_texte_connexion():
    t = texte_connexion([r"C:\Program Files\Giration\giration-mcp.exe"])
    assert 'claude mcp add giration -- "C:\\Program Files\\Giration\\giration-mcp.exe"' in t   # chemin avec espace
    bloc = json.loads(re.search(r"\{.*\}", t, re.S).group(0))
    assert bloc == {"mcpServers": {"giration": {"command": r"C:\Program Files\Giration\giration-mcp.exe", "args": []}}}
    assert "Serveurs MCP locaux" in t and "a_propos" in t and "'" not in t.replace("\\'", "")


def test_dialogue_copie(monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QDialog, QWidget

    from giration.gui import connexion_ia
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    monkeypatch.setattr(QDialog, "exec", lambda self: self.copier.click() or 0)
    connexion_ia.dialogue(parent)
    assert QGuiApplication.clipboard().text() == texte_connexion()
    assert parent._dialogue_ia.copier.text() == "Copié ✓"
