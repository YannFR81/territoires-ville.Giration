"""? > Connecter une IA (MCP) : commande, texte à coller, dossier du connecteur, fenêtre avec bouton Copier."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from giration.gui import connexion_ia  # noqa: E402
from giration.gui.connexion_ia import (EXE, ConnecteurOccupe, a_jour, commande_mcp, installer_connecteur,  # noqa: E402
                                       texte_connexion)


def test_commande_exe_et_sources():
    assert commande_mcp(gele=True, executable=r"C:\Programmes\Giration\Giration.exe") == \
        [r"C:\Programmes\Giration\giration-mcp.exe"]
    assert commande_mcp(gele=True, executable=r"C:\Programmes\Giration\Giration.exe", dossier=r"C:\Outils\mcp") == \
        [str(Path(r"C:\Outils\mcp") / EXE)]
    assert commande_mcp(gele=False, executable=r"C:\py\python.exe") == [r"C:\py\python.exe", "-m", "giration.serveur_mcp"]


def test_texte_connexion():
    t = texte_connexion([r"C:\Program Files\Giration\giration-mcp.exe"])
    assert 'claude mcp add giration -- "C:\\Program Files\\Giration\\giration-mcp.exe"' in t   # chemin avec espace
    bloc = json.loads(re.search(r"\{.*\}", t, re.S).group(0))
    assert bloc == {"mcpServers": {"giration": {"command": r"C:\Program Files\Giration\giration-mcp.exe", "args": []}}}
    assert 'agy mcp add giration -- "C:\\Program Files\\Giration\\giration-mcp.exe"' in t   # Antigravity
    assert "agy mcp list" in t and "NOUVELLE conversation" in t
    assert "Serveurs MCP locaux" in t and "a_propos" in t and "'" not in t.replace("\\'", "")


def _livre(tmp_path, contenu=b"exe v2"):
    d = tmp_path / "Giration"
    d.mkdir(exist_ok=True)
    (d / "Giration.exe").write_bytes(b"giration")
    (d / EXE).write_bytes(contenu)
    return d


def test_installer_connecteur(tmp_path):
    src = _livre(tmp_path) / EXE
    fixe = tmp_path / "fixe" / "mcp"                                   # créé au besoin
    cible = installer_connecteur(src, fixe)
    assert cible.read_bytes() == b"exe v2" and a_jour(src, fixe)
    src.write_bytes(b"exe v3")
    assert not a_jour(src, fixe)
    installer_connecteur(src, fixe)
    assert cible.read_bytes() == b"exe v3" and sorted(p.name for p in fixe.iterdir()) == [EXE]


def test_connecteur_occupe_reste_intact(tmp_path, monkeypatch):
    """Une IA a lancé l'exe : le remplacement échoue, l'ancien reste entier et aucun fichier à moitié copié."""
    src = _livre(tmp_path, b"nouveau") / EXE
    fixe = tmp_path / "fixe"
    fixe.mkdir()
    (fixe / EXE).write_bytes(b"ancien")

    def refuse(a, b):
        raise PermissionError(32, "utilisé par un autre processus")
    monkeypatch.setattr(connexion_ia.os, "replace", refuse)
    with pytest.raises(ConnecteurOccupe, match="quittez Claude Desktop"):
        installer_connecteur(src, fixe)
    assert (fixe / EXE).read_bytes() == b"ancien" and sorted(p.name for p in fixe.iterdir()) == [EXE]


@pytest.fixture
def qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _Reglages(dict):
    def value(self, k, d=None):
        return self.get(k, d)

    def setValue(self, k, v):
        self[k] = v


def test_dialogue_copie(qt, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QDialog, QWidget
    parent = QWidget()
    parent.reglages = _Reglages()
    monkeypatch.setattr(QDialog, "exec", lambda self: self.copier.click() or 0)
    connexion_ia.dialogue(parent)
    assert QGuiApplication.clipboard().text() == texte_connexion()
    assert parent._dialogue_ia.copier.text() == "Copié ✓"


def test_dialogue_choisir_le_dossier(qt, tmp_path, monkeypatch):
    """Exe gelé : « Choisir… » copie le connecteur dans le dossier fixe, le retient, et le texte copié le donne ;
    à la version suivante, « Mettre à jour le connecteur » le recopie au même endroit."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QDialog, QFileDialog, QWidget
    livre = _livre(tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(livre / "Giration.exe"))
    fixe = tmp_path / "Programs" / "Giration" / "mcp"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(fixe))
    parent = QWidget()
    parent.reglages = _Reglages()

    monkeypatch.setattr(connexion_ia, "dossier_propose", lambda: str(tmp_path / "Outils" / "Giration"))

    def exec1(dlg):
        assert dlg.maj.text() == "Installer le connecteur"            # dossier par défaut, encore vide
        dlg.choisir.click()
        assert dlg.maj.isEnabled() and "à jour" in dlg.note.text()
        dlg.copier.click()
        return 0
    monkeypatch.setattr(QDialog, "exec", exec1)
    connexion_ia.dialogue(parent)
    assert (fixe / EXE).read_bytes() == b"exe v2"
    assert parent.reglages[connexion_ia.CLE_DOSSIER] == str(fixe)
    assert "commande : " + subprocess.list2cmdline([str(fixe / EXE)]) in QGuiApplication.clipboard().text()

    (livre / EXE).write_bytes(b"exe v3")                               # nouvelle version de Giration

    def exec2(dlg):
        assert "pas celui de cette version" in dlg.note.text()
        dlg.maj.click()
        return 0
    monkeypatch.setattr(QDialog, "exec", exec2)
    connexion_ia.dialogue(parent)
    assert (fixe / EXE).read_bytes() == b"exe v3"


def test_dossier_par_defaut_et_premiere_copie(qt, tmp_path, monkeypatch):
    """Sans choix retenu, le connecteur va dans le dossier par défaut (C:\\Outils\\Giration) au premier « Copier
    pour mon IA » ; le texte copié donne ce chemin et le dossier est retenu."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QDialog, QWidget
    assert connexion_ia.dossier_propose() == (r"C:\Outils\Giration" if sys.platform.startswith("win")
                                               else str(Path.home() / "Outils" / "Giration"))
    livre = _livre(tmp_path)
    defaut = tmp_path / "Outils" / "Giration"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(livre / "Giration.exe"))
    monkeypatch.setattr(connexion_ia, "dossier_propose", lambda: str(defaut))
    parent = QWidget()
    parent.reglages = _Reglages()

    def exec1(dlg):
        assert "pas encore dans ce dossier" in dlg.note.text()
        dlg.copier.click()
        assert "à jour" in dlg.note.text() and dlg.maj.text() == "Mettre à jour le connecteur"
        return 0
    monkeypatch.setattr(QDialog, "exec", exec1)
    connexion_ia.dialogue(parent)
    assert (defaut / EXE).read_bytes() == b"exe v2"
    assert parent.reglages[connexion_ia.CLE_DOSSIER] == str(defaut)
    assert "commande : " + subprocess.list2cmdline([str(defaut / EXE)]) in QGuiApplication.clipboard().text()

    autre = tmp_path / "ailleurs"                                     # choix de l'utilisateur, retenu ensuite
    parent.reglages[connexion_ia.CLE_DOSSIER] = str(autre)
    monkeypatch.setattr(QDialog, "exec", lambda dlg: dlg.copier.click() or 0)
    connexion_ia.dialogue(parent)
    assert (autre / EXE).read_bytes() == b"exe v2" and parent.reglages[connexion_ia.CLE_DOSSIER] == str(autre)


def test_dossier_saisi_dans_la_case(qt, tmp_path, monkeypatch):
    """Le dossier se colle dans la case puis Entrée (le sélecteur de Windows entre dans un dossier tapé au lieu de
    le choisir) ; le dossier de Giration lui-même donne le connecteur livré, sans copie."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QFileDialog, QWidget
    livre = _livre(tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(livre / "Giration.exe"))
    monkeypatch.setattr(connexion_ia, "dossier_propose", lambda: str(tmp_path / "Outils" / "Giration"))
    parent = QWidget()
    parent.reglages = _Reglages()
    saisi = tmp_path / "Mes outils"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *a, **k: pytest.fail("Entrée dans la case a ouvert le sélecteur"))
    monkeypatch.setattr(QDialog, "done", lambda self, r: pytest.fail("Entrée dans la case a fermé la fenêtre"))

    def exec1(dlg):
        dlg.show()                                                      # bouton par défaut actif seulement affiché
        dlg.champ.setFocus()
        dlg.champ.setText(str(saisi) + "\\")
        QTest.keyClick(dlg.champ, Qt.Key_Return)
        assert dlg.champ.text() == str(saisi)
        dlg.champ.setText(str(livre))                                   # dossier de Giration
        QTest.keyClick(dlg.champ, Qt.Key_Return)
        dlg.copier.click()
        return 0
    monkeypatch.setattr(QDialog, "exec", exec1)
    connexion_ia.dialogue(parent)
    assert (saisi / EXE).read_bytes() == b"exe v2"
    assert parent.reglages[connexion_ia.CLE_DOSSIER] == ""
    assert "commande : " + subprocess.list2cmdline([str(livre / EXE)]) in QGuiApplication.clipboard().text()
