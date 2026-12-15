"""Outils MCP de pilotage direct de la fenêtre de Giration ouverte (demande de YannFR81, comme IngeTrazo).

Fonctions Python pures (sans ``mcp``) : elles parlent à la fenêtre par le pont local (``giration/pont.py``). Chaque
action est visible tout de suite à l'écran et s'annule dans Giration (Ctrl+Z, historique « IA : … »). Les outils qui
modifient le projet attendent la fin du calcul et rendent l'état de la fenêtre (verdict, conflits, mesures).
"""
from __future__ import annotations

import time
from typing import Optional

from ..pont import PasDeFenetre, appeler
from .socle import ErreurOutil, chemin_entree, fichiers_sortie

ATTENTE_CALCUL = 60.0


def _fenetre(outil: str, **args):
    try:
        return appeler(outil, {k: v for k, v in args.items() if v is not None})
    except PasDeFenetre as exc:
        raise ErreurOutil(str(exc)) from exc
    except ValueError as exc:
        raise ErreurOutil(str(exc.args[0] if exc.args else exc)) from exc


def _apres_calcul(etat: dict) -> dict:
    fin = time.monotonic() + ATTENTE_CALCUL
    while etat.get("calcul_en_cours") and time.monotonic() < fin:
        time.sleep(0.25)
        etat = _fenetre("etat")
    return etat


def fenetre_etat() -> dict:
    """État de la fenêtre de Giration ouverte sur ce PC (pilotage direct) : projet, plan DXF et ses calques
    (contrôle, affiché), variantes, véhicule, points du tracé (Lambert-93), verdict affiché (POSSIBLE, POSSIBLE AVEC
    RÉSERVES, IMPOSSIBLE), conflits avec les bordures du plan, mesures et dernière action de l'historique.
    À appeler d'abord : l'erreur dit d'ouvrir Giration si aucune fenêtre n'écoute."""
    return _apres_calcul(_fenetre("etat"))


def fenetre_importer_plan_dxf(chemin: str, systeme: str = "", controles: Optional[dict[str, str]] = None,
                              calques_masques: Optional[list[str]] = None, ignorer_chaussee: bool = True) -> dict:
    """Importe le plan DXF du projet DANS la fenêtre de Giration (fond affiché, bordures contrôlées), comme le menu
    DXF > Importer. ``systeme`` : imposé si le plan n'est pas reconnu (« CC44 », « L93 »…). ``controles`` :
    {calque: « bordure » | « obstacle » | « franchissable » | « fond »} en plus des contrôles proposés d'après les
    noms (voir lire_plan_dxf). ``calques_masques`` : calques non affichés. Annulable (Ctrl+Z)."""
    p = chemin_entree(chemin, (".dxf",))
    return _apres_calcul(_fenetre("importer_plan_dxf", chemin=str(p), systeme=systeme or "", controles=controles,
                                  masques=calques_masques, ignorer_chaussee=bool(ignorer_chaussee)))


def fenetre_calques_plan_dxf(masquer: Optional[list[str]] = None, afficher: Optional[list[str]] = None,
                             controles: Optional[dict[str, str]] = None) -> dict:
    """Calques du plan DXF chargé dans la fenêtre : ``masquer`` / ``afficher`` des calques (affichage seul),
    ``controles`` {calque: « bordure » | « obstacle » | « franchissable » | « fond »} pour changer ce qui est
    contrôlé. Annulable (Ctrl+Z)."""
    return _apres_calcul(_fenetre("calques_plan_dxf", masquer=masquer, afficher=afficher, controles=controles))


def fenetre_retirer_plan_dxf() -> dict:
    """Retire le plan DXF de la fenêtre (fond et bordures contrôlées). Annulable (Ctrl+Z)."""
    return _apres_calcul(_fenetre("retirer_plan_dxf"))


def fenetre_vehicule(vehicule: str) -> dict:
    """Véhicule de la variante active dans la fenêtre (identifiant, ou mot-clé qui n'en désigne qu'un : voir
    vehicules). Le calcul est relancé à l'écran. Annulable (Ctrl+Z)."""
    return _apres_calcul(_fenetre("vehicule", vehicule=vehicule))


def fenetre_tracer(points: list[list[float]], rayons: Optional[list[Optional[float]]] = None, systeme: str = "L93",
                   conduite: str = "") -> dict:
    """Dessine le trajet de la variante active dans la fenêtre, comme l'outil Tracer : ``points`` = départ, sommets,
    arrivée [x, y] en mètres (milieu de l'essieu avant), dans ``systeme`` (« L93 », ou « CC44 »… pour des points lus
    dans le plan DXF ; « local » pour un projet hors métropole). ``rayons`` : un par point, rayon du virage imposé au
    sommet (None ou 0 = automatique ; ignoré au départ et à l'arrivée). ``conduite`` : prudent, normal ou expérimenté.
    Rend l'état après calcul : verdict, conflits avec les bordures du plan, mesures. Annulable (Ctrl+Z)."""
    return _apres_calcul(_fenetre("tracer", points=points, rayons=rayons, systeme=systeme or "L93",
                                  conduite=conduite or ""))


def fenetre_nouvelle_variante(nom: str = "") -> dict:
    """Nouvelle variante (copie de l'active, qui devient active) dans la fenêtre, pour comparer un autre véhicule ou
    un autre trajet. Annulable (Ctrl+Z)."""
    return _apres_calcul(_fenetre("nouvelle_variante", nom=nom or ""))


def fenetre_choisir_variante(nom: str) -> dict:
    """Rend active la variante ``nom`` dans la fenêtre."""
    return _apres_calcul(_fenetre("choisir_variante", nom=nom))


def fenetre_annuler() -> dict:
    """Annule la dernière action dans la fenêtre (comme Ctrl+Z), qu'elle vienne de l'IA ou de l'utilisateur."""
    return _apres_calcul(_fenetre("annuler"))


def fenetre_retablir() -> dict:
    """Rétablit l'action annulée dans la fenêtre (comme Ctrl+Y)."""
    return _apres_calcul(_fenetre("retablir"))


def fenetre_centrer() -> dict:
    """Centre la vue de la fenêtre sur les trajets (ou sur le plan DXF s'il n'y a pas encore de trajet)."""
    return _fenetre("centrer")


def fenetre_capture(chemin: str, ecraser: bool = False) -> dict:
    """Capture d'écran de la fenêtre de Giration (PNG, chemin absolu) : pour voir le résultat ou le montrer.
    Aucun fichier remplacé sans ``ecraser=True``."""
    (p,) = fichiers_sortie([chemin], ecraser=ecraser)
    if p.suffix.lower() != ".png":
        raise ErreurOutil("La capture est une image .png.")
    return _fenetre("capture", chemin=str(p))


OUTILS_FENETRE = [fenetre_etat, fenetre_importer_plan_dxf, fenetre_calques_plan_dxf, fenetre_retirer_plan_dxf,
                  fenetre_vehicule, fenetre_tracer, fenetre_nouvelle_variante, fenetre_choisir_variante,
                  fenetre_annuler, fenetre_retablir, fenetre_centrer, fenetre_capture]
