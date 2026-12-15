"""Plan DXF du projet dans la fenêtre, hors écran et hors ligne : import (dialogue des calques), fond dessiné, bordures
contrôlées, projet enregistré puis rouvert, annulation, réimport sans doublon, plan déplacé, retrait."""
import json
import math
import os
import shutil
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ezdxf = pytest.importorskip("ezdxf")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from giration.exports.reprojection import changement  # noqa: E402
from giration.plan_dxf import SOURCE  # noqa: E402

X0, Y0 = 1_619_790.0, 3_142_730.0          # Garrevaques, CC44


def _plan(chemin):
    """Projet en CC44 : une bordure qui barre la route (est-ouest), un îlot, un mur, un axe (fond)."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_lwpolyline([(X0 + 20, Y0 - 6), (X0 + 20, Y0 + 6)], dxfattribs={"layer": "BORDURE_I1"})
    msp.add_lwpolyline([(X0 + 40, Y0 + 8), (X0 + 48, Y0 + 8), (X0 + 48, Y0 + 10), (X0 + 40, Y0 + 10)], close=True,
                       dxfattribs={"layer": "ILOT"})
    msp.add_line((X0 - 10, Y0 + 30), (X0 + 60, Y0 + 30), dxfattribs={"layer": "MUR"})
    msp.add_line((X0 - 30, Y0), (X0 + 80, Y0), dxfattribs={"layer": "AXE"})
    doc.saveas(chemin)
    return chemin


@pytest.fixture()
def fenetre(tmp_path):
    app = QApplication.instance() or QApplication([])
    app.setOrganizationName("Giration Tests")
    app.setApplicationName("Giration")
    from PySide6.QtCore import QSettings
    from giration.gui.fenetre import FenetreGiration
    avant = {k: QSettings().value(k) for k in QSettings().allKeys()}   # réglages partagés avec test_fenetre_lot2 :
    f = FenetreGiration()
    f.client.obtenir_json = lambda url, rappel, essai=1: rappel(None, "hors ligne")
    f.dossier_essai = tmp_path
    yield f
    f.modifie = False
    f.close()
    r = QSettings()                                          # rendus tels quels à la fin (vue, géométrie…)
    r.clear()
    for k, v in avant.items():
        r.setValue(k, v)


def _attendre(f, n=80):
    for _ in range(n):
        f.pool.waitForDone(100)
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _importer(f, chemin, monkeypatch, retoucher=None):
    from giration.gui import outils_plan

    def exec_(dlg):
        if retoucher:
            retoucher(dlg)
        return QDialog.Accepted
    monkeypatch.setattr(outils_plan.DialoguePlan, "exec", exec_)
    return f.importer_plan_dxf(str(chemin))


def test_menu_dxf(fenetre, tmp_path, monkeypatch):
    """Menu DXF dans la barre du haut, après Carte (demande de YannFR81) : import toujours actif, Calques et Retirer
    grisés sans plan ; ces entrées ne sont plus dans Fichier."""
    f = fenetre
    menus = [a.text().replace("&", "") for a in f.menuBar().actions()]
    assert menus.index("DXF") == menus.index("Carte") + 1
    dxf = f.menu_dxf
    textes = [a.text() for a in dxf.actions()]
    assert textes == ["Importer un plan DXF du projet (AutoCAD, COVADIS)…", "Calques du plan DXF…", "Retirer le plan DXF"]
    assert not any("plan DXF" in b.text() for b in f.menu_fichier.actions())   # (QAction.menu() : PySide le détruirait)
    f._maj_actions_plan()
    assert dxf.actions()[0].isEnabled() and not f.act_calques_plan.isEnabled() and not f.act_retirer_plan.isEnabled()
    assert _importer(f, _plan(tmp_path / "carrefour_cc44.dxf"), monkeypatch)
    f._redessiner()
    assert f.act_calques_plan.isEnabled() and f.act_retirer_plan.isEnabled()


def test_plan_dessine_sous_la_vue_apres_une_vue_lointaine(fenetre, tmp_path, monkeypatch):
    """Essai de YannFR81 (Garrevaques) : la vue était ailleurs avant l'import ; le repère d'affichage, calé sur
    l'ancienne vue, dessinait le plan à des kilomètres du carrefour. Il doit suivre le plan."""
    f = fenetre
    f.carte.centrer(48.8566, 2.3522, 16)                     # Paris, à 550 km du plan
    f._repere()                                              # repère calé sur Paris
    assert _importer(f, _plan(tmp_path / "carrefour_cc44.dxf"), monkeypatch)
    f._redessiner()
    its = f.carte.calques.get("plan_dxf", [])
    r = its[0].sceneBoundingRect()
    for it in its[1:]:
        r = r.united(it.sceneBoundingRect())
    attendu = f._repere(*f.plan.centre).point(*f.plan.centre)
    ecart = math.hypot(r.center().x() - attendu.x(), r.center().y() - attendu.y())
    assert ecart < 0.5, f"plan dessiné à {ecart:.0f} unités de scène de sa place"


def test_parcours_plan_dxf(fenetre, tmp_path, monkeypatch):
    f = fenetre
    chemin = _plan(tmp_path / "carrefour_cc44.dxf")
    assert _importer(f, chemin, monkeypatch)
    # calques proposés d'après leur nom : BORDURE_I1 et ILOT en bordure basse, MUR en mur, AXE en fond
    du_plan = [c for c in f.projet.contraintes if c.get("source") == SOURCE]
    assert sorted((c["calque"], c["type"]) for c in du_plan) == [("BORDURE_I1", "bordure"), ("ILOT", "bordure"),
                                                                ("MUR", "obstacle")]
    assert f.projet.ignorer_chaussee and f.projet.plan_dxf["systeme"] == "CC44"
    assert f.act_retirer_plan.isEnabled() and f.act_calques_plan.isEnabled()
    assert len(f.carte.calques.get("plan_dxf", [])) == 4                    # un tracé par calque et couleur
    # trajet tout droit le long de l'axe : il traverse la bordure du plan → impossible
    ch = changement("L93", source="CC44")
    f.variante.points = [list(ch.point(X0 - 20, Y0 - 2)), list(ch.point(X0 + 70, Y0 - 2))]
    f.variante.rayons = [None, None]
    f._changer("Trajet")
    _attendre(f)
    assert f.resultat is not None
    assert any(k.traverse and k.type == "bordure" for k in f.conflits)
    assert f.verdict.text().startswith("<b>Impossible")
    # enregistrement, réouverture : plan rechargé, bordures gardées
    f.chemin = tmp_path / "essai.giration"
    f.enregistrer()
    d = json.loads((tmp_path / "essai.giration").read_text(encoding="utf-8"))
    assert d["plan_dxf"]["chemin"].endswith("carrefour_cc44.dxf")
    f.plan = None
    f.ouvrir(str(tmp_path / "essai.giration"))
    _attendre(f)
    assert f.plan is not None and len(f.carte.calques.get("plan_dxf", [])) == 4
    assert sum(c.get("source") == SOURCE for c in f.projet.contraintes) == 3
    # réimport avec un calque masqué et l'axe en mur : remplacement, pas de doublon
    def retoucher(dlg):
        dlg.coches["AXE"].setChecked(False)
        dlg.combos["ILOT"].setCurrentIndex(dlg.combos["ILOT"].findData("franchissable"))
    assert _importer(f, chemin, monkeypatch, retoucher)
    du_plan = [c for c in f.projet.contraintes if c.get("source") == SOURCE]
    assert sorted((c["calque"], c["type"]) for c in du_plan) == [("BORDURE_I1", "bordure"), ("ILOT", "franchissable"),
                                                                ("MUR", "obstacle")]
    assert len(f.carte.calques.get("plan_dxf", [])) == 3 and f.projet.plan_dxf["masques"] == ["AXE"]
    # annulation : on revient au plan précédent (ILOT en bordure basse)
    f.annuler()
    _attendre(f)
    assert any(c.get("calque") == "ILOT" and c["type"] == "bordure" for c in f.projet.contraintes)
    # couche masquée par le menu Couches
    f.ck_plan.setChecked(False)
    assert not f.carte.calques.get("plan_dxf")
    f.ck_plan.setChecked(True)
    assert f.carte.calques.get("plan_dxf")
    # retrait : fond et bordures du plan enlevés, une bordure relevée à la main est gardée
    f.projet.contraintes.append({"type": "bordure", "points": [[0, 0], [1, 1]], "ferme": False})
    f.retirer_plan_dxf()
    assert f.projet.plan_dxf is None and not f.carte.calques.get("plan_dxf")
    assert [c.get("source") for c in f.projet.contraintes] == [None]


def test_plan_deplace(fenetre, tmp_path, monkeypatch):
    """Le DXF a été déplacé : le projet s'ouvre, les bordures du plan restent contrôlées, sans le fond."""
    f = fenetre
    chemin = _plan(tmp_path / "a.dxf")
    assert _importer(f, chemin, monkeypatch)
    f.chemin = tmp_path / "p.giration"
    f.enregistrer()
    shutil.move(chemin, tmp_path / "ailleurs.dxf")
    f.plan = None
    f.ouvrir(str(tmp_path / "p.giration"))
    _attendre(f)
    assert f.plan is None and not f.carte.calques.get("plan_dxf")
    assert sum(c.get("source") == SOURCE for c in f.projet.contraintes) == 3
    assert "introuvable" in f.bandeau.texte.text()
    assert f.act_retirer_plan.isEnabled() and not f.act_calques_plan.isEnabled()


def test_plan_local_demande_le_systeme(fenetre, tmp_path, monkeypatch):
    """Plan en repère local : Giration demande le système ; un refus n'importe rien."""
    from PySide6.QtWidgets import QInputDialog
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "BORDURE"})
    doc.saveas(tmp_path / "local.dxf")
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("", False)))
    assert not fenetre.importer_plan_dxf(str(tmp_path / "local.dxf"))
    assert fenetre.projet.plan_dxf is None
