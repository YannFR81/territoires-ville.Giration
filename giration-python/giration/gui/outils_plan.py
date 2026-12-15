"""Plan DXF du projet dans la fenêtre (``class FenetreGiration(OutilsPlanDXF, OutilsLot2, QMainWindow)``).

DXF > Importer un plan DXF du projet : le plan (AutoCAD, COVADIS, en Lambert-93 ou CC) s'affiche sous l'épure,
calé sur la carte ; les calques choisis deviennent des bordures basses, bordures hautes ou murs, bordures
franchissables, contrôlées comme celles relevées sur la photo. Pour un carrefour en projet, la photo ne montre pas
encore les bordures : c'est le plan qui fait foi.

Le projet .giration garde le chemin du plan, son système et le choix des calques ; les bordures issues du plan y sont
enregistrées (le contrôle reste possible si le DXF a été déplacé, seul le fond manque alors).
"""
from __future__ import annotations

import html
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QIcon, QPainterPath, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGraphicsPathItem,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from ..georef import Georef
from ..plan_dxf import PlanNonGeoreference, SOURCE, calques, lire_plan, proposer_type, sans_plan, vers_contraintes
from ..projections import SYSTEMES
from .carte import crayon

Z_PLAN = -30                      # au-dessus des tuiles (photo, plan IGN), sous la chaussée et l'épure
CHOIX = [(None, "Fond seulement"), ("bordure", "Bordure basse (roues)"),
         ("obstacle", "Bordure haute ou mur (rien ne passe)"), ("franchissable", "Bordure franchissable (réserve)")]


def couleur_trait(rgb) -> QColor:
    """Couleur d'affichage : le blanc et les gris très clairs d'AutoCAD (fond noir) passent en gris foncé."""
    r, g, b = rgb
    if min(r, g, b) > 200:
        return QColor(45, 45, 45)
    return QColor(r, g, b)


class DialoguePlan(QDialog):
    """Choix des calques : affichés ou non, et contrôlés comme bordure, mur, bordure franchissable ou simple fond."""

    def __init__(self, parent, plan, types: Optional[dict] = None, masques: Optional[list] = None,
                 ignorer: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Plan DXF du projet")
        self.resize(760, 560)
        lay = QVBoxLayout(self)
        n = sum(plan.objets.values())
        lignes = [f"<b>{html.escape(plan.chemin.name)}</b> — {n} objets lus, coordonnées <b>{SYSTEMES[plan.systeme].nom}</b>.",
                  f"<span style='color:gray'>Calage : {html.escape(plan.methode)}.</span>"]
        if plan.ecartes:
            lignes.append(f"{plan.ecartes} objet(s) loin du projet (cartouche, légende à l’origine…) écarté(s).")
        lignes.append("Choisissez les calques contrôlés : les roues ne franchissent pas une <b>bordure basse</b>, rien "
                      "ne passe une <b>bordure haute ou un mur</b>, une <b>bordure franchissable</b> donne une réserve. "
                      "Les autres calques restent un fond de plan.")
        for t in lignes:
            lbl = QLabel(t)
            lbl.setWordWrap(True)
            lay.addWidget(lbl)
        cs = calques(plan)
        types = types if types is not None else {c.nom: proposer_type(c.nom) for c in cs}
        masques = set(masques or [])
        self.table = QTableWidget(len(cs), 4)
        self.table.setHorizontalHeaderLabels(["Afficher", "Calque", "Objets, longueur", "Contrôle"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.combos: dict[str, QComboBox] = {}
        self.coches: dict[str, QCheckBox] = {}
        for i, c in enumerate(cs):
            ck = QCheckBox()
            ck.setChecked(c.nom not in masques)
            self.coches[c.nom] = ck
            self.table.setCellWidget(i, 0, ck)
            pm = QPixmap(14, 14)
            pm.fill(couleur_trait(c.couleur))
            it = QTableWidgetItem(QIcon(pm), c.nom)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 1, it)
            it = QTableWidgetItem(f"{c.objets} — {c.longueur:,.0f} m".replace(",", " "))
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 2, it)
            cb = QComboBox()
            for code, libelle in CHOIX:
                cb.addItem(libelle, code)
            cb.setCurrentIndex(max(0, cb.findData(types.get(c.nom))))
            self.combos[c.nom] = cb
            self.table.setCellWidget(i, 3, cb)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        self.ck_ignorer = QCheckBox("Carrefour en projet : ne pas tenir compte de la chaussée BD TOPO (pointillé bleu "
                                    "ciel), ni du calage des clics sur ses voies")
        self.ck_ignorer.setChecked(ignorer)
        lay.addWidget(self.ck_ignorer)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Annuler")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def choix(self) -> tuple[dict, list, bool]:
        types = {nom: cb.currentData() for nom, cb in self.combos.items() if cb.currentData()}
        masques = sorted(nom for nom, ck in self.coches.items() if not ck.isChecked())
        return types, masques, self.ck_ignorer.isChecked()


class OutilsPlanDXF:
    # ================================================================== état et menus
    def _init_plan(self) -> None:
        """À appeler au début de ``FenetreGiration.__init__``."""
        self.plan = None                                  # plan_dxf.PlanDXF chargé (géométrie), ou None
        self._cle_plan = None                             # dessin en cache : (plan, repère, masques, visible)
        self._plan_echec: Optional[tuple] = None          # (chemin, système) du plan illisible (message donné une fois)

    def _menu_plan(self, m) -> None:
        """Entrées du menu DXF (barre du haut, après Carte) : l'import est toujours actif ; Calques et Retirer sont
        grisés tant qu'aucun plan n'est chargé (``_maj_actions_plan``)."""
        m.setToolTipsVisible(True)
        a = m.addAction("Importer un plan DXF du projet (AutoCAD, COVADIS)…")
        a.setToolTip("Plan en Lambert-93 ou CC : affiché sous l’épure ; les calques de bordures sont contrôlés")
        a.triggered.connect(lambda _=False: self.importer_plan_dxf())
        self.act_calques_plan = m.addAction("Calques du plan DXF…")
        self.act_calques_plan.triggered.connect(self.calques_plan_dxf)
        self.act_retirer_plan = m.addAction("Retirer le plan DXF")
        self.act_retirer_plan.triggered.connect(self.retirer_plan_dxf)

    def _couche_plan(self, couche) -> None:
        """Case du menu Couches."""
        self.ck_plan = couche("Plan DXF du projet", "Fond vectoriel du plan importé (DXF > Importer un plan DXF du projet)",
                              True, lambda _: self._dessiner_plan(forcer=True))

    def _maj_actions_plan(self) -> None:
        if not hasattr(self, "act_calques_plan"):
            return
        a = self.projet.plan_dxf is not None
        self.act_calques_plan.setEnabled(a and self.plan is not None)
        self.act_retirer_plan.setEnabled(a)

    # ================================================================== import
    def _lire_plan(self, chemin: str, systeme: Optional[str] = None):
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return lire_plan(chemin, systeme)
        finally:
            QGuiApplication.restoreOverrideCursor()

    def importer_plan_dxf(self, chemin: Optional[str] = None) -> bool:
        if chemin is None:
            chemin, _ = QFileDialog.getOpenFileName(self, "Importer un plan DXF du projet", self._dossier(),
                                                    "Plans DXF (*.dxf)")
            if not chemin:
                return False
        if self.projet.systeme is None and any(v.points for v in self.projet.variantes):
            QMessageBox.warning(self, "Plan DXF", "Ce projet est dans un plan local (hors métropole) : le plan DXF ne "
                                "peut pas y être calé. Commencez un nouveau projet.")
            return False
        try:
            plan = self._lire_plan(chemin)
        except PlanNonGeoreference as exc:
            codes = list(SYSTEMES)
            libelles = [SYSTEMES[c].nom for c in codes]
            choix, ok = QInputDialog.getItem(self, "Plan DXF", f"{exc}\n\nSi le plan est bien géoréférencé, "
                                             "indiquez son système :", libelles, 0, False)
            if not ok:
                return False
            try:
                plan = self._lire_plan(chemin, codes[libelles.index(choix)])
            except (OSError, ValueError) as exc2:
                QMessageBox.warning(self, "Plan DXF", str(exc2))
                return False
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Plan DXF", f"Impossible de lire le plan :\n{exc}")
            return False
        anc = self.projet.plan_dxf or {}
        memes = anc.get("chemin") == str(Path(chemin).resolve())
        dlg = DialoguePlan(self, plan, anc.get("types") if memes else None, anc.get("masques") if memes else None,
                           True if not memes else self.projet.ignorer_chaussee)
        if dlg.exec() != QDialog.Accepted:
            return False
        self.appliquer_plan(plan, *dlg.choix())
        return True

    def appliquer_plan(self, plan, types: dict, masques: list, ignorer: bool, centrer: bool = True) -> None:
        """Pose le plan dans le projet : fond, bordures des calques choisis, option de la chaussée BD TOPO."""
        if not any(v.points for v in self.projet.variantes) and not sans_plan(self.projet.contraintes):
            if self.geo.systeme != "L93":
                self.geo = Georef("L93")
                self.repere = None
            self.projet.systeme, self.projet.origine = "L93", None
        self.plan = plan
        self._plan_echec = None
        self.projet.plan_dxf = {"chemin": str(Path(plan.chemin).resolve()), "systeme": plan.systeme,
                                "masques": list(masques), "types": dict(types)}
        nouvelles = vers_contraintes(plan, types)
        self.projet.contraintes = sans_plan(self.projet.contraintes) + nouvelles
        self.projet.ignorer_chaussee = bool(ignorer)
        self._cle_plan = None
        if centrer:
            self.centrer_plan()
        self._changer(f"Plan DXF : {Path(plan.chemin).name} ({len(nouvelles)} bordure(s) et obstacle(s))")
        n = {t: sum(1 for c in nouvelles if c["type"] == t) for t in ("bordure", "obstacle", "franchissable")}
        self.statusBar().showMessage(
            f"Plan DXF calé ({SYSTEMES[plan.systeme].nom}) : {n['bordure']} bordure(s) basse(s), "
            f"{n['obstacle']} bordure(s) haute(s) ou mur(s), {n['franchissable']} bordure(s) franchissable(s) "
            "contrôlées. Tracez le trajet sur le plan.", 12000)

    def calques_plan_dxf(self) -> None:
        if self.plan is None or self.projet.plan_dxf is None:
            return
        pd = self.projet.plan_dxf
        dlg = DialoguePlan(self, self.plan, pd.get("types"), pd.get("masques"), self.projet.ignorer_chaussee)
        if dlg.exec() == QDialog.Accepted:
            self.appliquer_plan(self.plan, *dlg.choix(), centrer=False)

    def retirer_plan_dxf(self) -> None:
        if self.projet.plan_dxf is None:
            return
        self.projet.plan_dxf = None
        self.projet.contraintes = sans_plan(self.projet.contraintes)
        self.plan = None
        self._changer("Plan DXF retiré")

    def centrer_plan(self) -> None:
        if self.plan is None:
            return
        xmin, ymin, xmax, ymax = self.plan.emprise
        lat, lon = Georef("L93").vers_geo((xmin + xmax) / 2, (ymin + ymax) / 2)
        self.carte.ajuster(lat, lon, max(30.0, 0.55 * max(xmax - xmin, ymax - ymin)))

    # ================================================================== dessin
    def _synchroniser_plan(self) -> None:
        """Le plan chargé suit le projet (ouverture, annulation, nouveau projet)."""
        pd = self.projet.plan_dxf
        if pd is None:
            self.plan = None
            return
        if self.plan is not None and str(Path(self.plan.chemin).resolve()) == pd.get("chemin") \
                and self.plan.systeme == pd.get("systeme"):
            return
        if self._plan_echec == (pd.get("chemin"), pd.get("systeme")):
            return
        try:
            self.plan = self._lire_plan(pd["chemin"], pd.get("systeme"))
        except (OSError, ValueError, KeyError) as exc:
            self.plan = None
            self._plan_echec = (pd.get("chemin"), pd.get("systeme"))
            nb = sum(1 for c in self.projet.contraintes if c.get("source") == SOURCE)
            self.bandeau.afficher(f"<b>Plan DXF introuvable ou illisible</b> ({html.escape(str(pd.get('chemin')))}) : {html.escape(str(exc))}<br>Les {nb} "
                                  "bordure(s) issues du plan restent contrôlées ; réimportez le plan (DXF > Importer "
                                  "un plan DXF du projet) pour retrouver le fond.", duree_ms=20000)

    def _dessiner_plan(self, forcer: bool = False) -> None:
        """Fond vectoriel du plan : un tracé par calque et par couleur (dessin mis en cache)."""
        self._synchroniser_plan()
        self._maj_actions_plan()
        visible = getattr(self, "ck_plan", None) is None or self.ck_plan.isChecked()
        if self.plan is None or not visible:
            self.carte.vider("plan_dxf")
            self._cle_plan = None
            return
        rep = self._repere()
        if rep is None:
            return
        masques = tuple((self.projet.plan_dxf or {}).get("masques") or [])
        cle = (id(self.plan), id(rep), masques)
        if cle == self._cle_plan and not forcer:
            return
        self.carte.vider("plan_dxf")
        groupes: dict = {}
        for l in self.plan.lignes:
            if l.calque in masques:
                continue
            ch = groupes.setdefault((l.calque, l.couleur), QPainterPath())
            pts = rep.points(l.points)
            ch.moveTo(pts[0])
            for p in pts[1:]:
                ch.lineTo(p)
            if l.ferme:
                ch.closeSubpath()
        for (calque, couleur), ch in groupes.items():
            it = QGraphicsPathItem(ch)
            it.setPen(crayon(couleur_trait(couleur), 1.1))
            it.setBrush(QBrush(Qt.NoBrush))
            it.setToolTip(f"Plan DXF — calque {calque}")
            self.carte.ajouter("plan_dxf", it, Z_PLAN)
        self._cle_plan = cle
