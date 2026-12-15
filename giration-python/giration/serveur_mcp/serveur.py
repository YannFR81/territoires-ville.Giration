"""Serveur MCP de Giration : fiche du logiciel et liste des outils (le reste est dans le socle commun)."""
from __future__ import annotations

from .. import DEVISE, __version__
from .outils import OUTILS
from .socle import Logiciel, creer_serveur, lancer

LOGICIEL = Logiciel(
    nom="Giration",
    version=__version__,
    origine="Giration 3.3 du CERTU / CEREMA (Visual Basic 6)",
    description="Épures de giration des véhicules : bibliothèque de véhicules, calcul sur un tracé, plans DXF "
                "AutoCAD / COVADIS en Lambert-93 ou CC, contrôle des bordures et obstacles du plan du projet.",
    instructions=(
        "Coordonnées en mètres ; le tracé est celui du milieu de l’essieu avant. Les plans DXF sont en Lambert-93 ou "
        "dans une zone CC (CC44 dans le Tarn). Pour un carrefour en projet : lire_plan_dxf pour voir les calques et "
        "les contrôles proposés, puis controler_trajet_sur_plan avec le trajet dessiné dans le plan (calque GIR_AXE). "
        "Les chemins de fichiers sont absolus ; aucun fichier n’est remplacé sans ecraser=True. Verdicts : POSSIBLE, "
        "POSSIBLE AVEC RÉSERVES, IMPOSSIBLE. Pour agir DANS la fenêtre de Giration ouverte sur ce PC (ce que "
        "l’utilisateur voit) : outils fenetre_* (fenetre_etat d’abord, puis fenetre_importer_plan_dxf, "
        "fenetre_calques_plan_dxf, fenetre_vehicule, fenetre_tracer, fenetre_capture) ; chaque action s’annule "
        "(Ctrl+Z). Les autres outils calculent sans rien afficher."),
    depot="https://github.com/YannFR81/territoires-ville.Giration",
    complements={"devise": DEVISE},
)


def serveur():
    return creer_serveur(LOGICIEL, OUTILS)


def main() -> None:
    import sys
    if any(a in ("--version", "-V") for a in sys.argv[1:]):
        print(f"{LOGICIEL.nom} {LOGICIEL.version} — serveur MCP")
        return
    lancer(LOGICIEL, OUTILS)
