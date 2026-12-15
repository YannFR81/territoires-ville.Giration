"""Outils MCP de Giration : fonctions Python pures (sans ``mcp``), testables seules, qui rendent des dictionnaires.

Coordonnées en mètres. Un tracé est celui du milieu de l'essieu avant. Les plans DXF sont en Lambert-93 ou dans une
zone CC (CC42 à CC50), ou en repère local pour ``calculer_dxf``.
"""
from __future__ import annotations

import functools
import math
from pathlib import Path
from typing import Optional, Union

import numpy as np

from .socle import ErreurOutil, chemin_entree, fichiers_sortie
from .socle import dossier_sortie as _dossier

CONDUITES = {"prudent": "prudent", "prudente": "prudent", "normal": "normal", "normale": "normal",
             "experimente": "expérimenté", "expérimenté": "expérimenté", "experimentee": "expérimenté",
             "expérimentée": "expérimenté"}
FORMATS = ("dxf", "kml", "geojson", "json", "txt")


@functools.lru_cache(maxsize=1)
def _bibliotheque():
    from ..vehicule import Bibliotheque
    return Bibliotheque()


def _vehicule(cle: str):
    if not cle or not cle.strip():
        raise ErreurOutil("Indiquez un véhicule (identifiant ou mot-clé : voir l’outil vehicules).")
    return _bibliotheque().get(cle.strip())


def _conduite(conduite: str) -> str:
    c = CONDUITES.get((conduite or "normal").strip().lower())
    if c is None:
        raise ErreurOutil(f"Conduite inconnue : « {conduite} » (prudent, normal ou expérimenté).")
    return c


def _resume(res) -> dict:
    """Synthèse d'un calcul : verdict, mesures, alertes, compte rendu."""
    return {
        "vehicule": {"id": res.vehicule.id, "nom": res.vehicule.nom},
        "trace": {"nom": res.trace.nom, "longueur_m": res.trace.longueur} if res.trace is not None else None,
        "verdict": res.verdict(),
        "faisable": res.faisable,
        "mesures": res.mesures(),
        "alertes": [{"niveau": a.niveau, "message": a.message, "abscisse_m": a.s, "x": a.x, "y": a.y}
                    for a in res.alertes],
        "systeme": res.systeme,
        "rapport": res.rapport(),
    }


# ---------------------------------------------------------------------------------------------------- véhicules
def vehicules(recherche: str = "") -> dict:
    """Véhicules de la bibliothèque (CERTU / CEREMA et constructeurs) : identifiant, nom, famille. ``recherche`` :
    mots à trouver dans l'identifiant ou le nom (ex. « semi », « bus articulé », « BOM ») ; vide = tous."""
    b = _bibliotheque()
    vs = b.chercher(recherche) if recherche and recherche.strip() else list(b)
    return {"bibliotheque": b.titre, "version": b.version, "nombre": len(vs),
            "vehicules": [{"id": v.id, "nom": v.nom, "famille": v.categorie} for v in vs]}


def fiche_vehicule(vehicule: str) -> dict:
    """Fiche d'un véhicule (identifiant exact, ou mot-clé qui n'en désigne qu'un) : dimensions, braquage, rayon
    minimal du tracé (milieu de l'essieu avant), rayons en régime permanent, notes."""
    from ..vehicule import rayons_permanents
    v = _vehicule(vehicule)
    rp = rayons_permanents(v, v.alpha_max_permanent or v.alpha_max)
    return {"id": v.id, "nom": v.nom, "famille": v.categorie, "longueur_m": v.longueur_totale, "largeur_m": v.largeur,
            "braquage_max_deg": math.degrees(v.alpha_max), "vitesse_braquage_deg_s": math.degrees(v.vitesse_braquage),
            "remorques": v.nb_remorques, "rayon_trace_min_m": v.rayon_P_min(),
            "rayon_exterieur_caisse_m": max(r.ext_murs for r in rp),
            "rayon_interieur_roues_m": min(r.int_trottoirs for r in rp),
            "notes": list(v.notes or []), "description": v.description()}


# ---------------------------------------------------------------------------------------------------- calculs
def calculer_trace(vehicule: str, morceaux: list[list[Union[float, str]]], x0: float = 0.0, y0: float = 0.0,
                   cap_deg: float = 0.0, conduite: str = "normal", systeme: Optional[str] = None) -> dict:
    """Épure d'un véhicule sur un tracé décrit morceau par morceau, sans fichier. ``morceaux`` : suite de
    [longueur_m, rayon_m] (rayon 0 = droite ; positif = virage à gauche, négatif = à droite) ou
    ["angle", rayon_m, deviation_deg] : dans cette forme, c'est la déviation qui donne le sens (positive à gauche,
    négative à droite) et le rayon s'écrit positif ; un rayon négatif n'est accepté qu'avec une déviation négative
    (ex. ["angle", 12, -90] = virage à droite de 90° sur R 12 m). Départ en (x0, y0), cap en degrés depuis l'axe des
    X (0 = vers l'Est, 90 = vers le Nord). ``systeme`` : « L93 », « CC44 »… si (x0, y0) sont géoréférencés (les
    dimensions du véhicule sont alors corrigées de l'altération de la projection), sinon repère local.
    Rend le verdict (POSSIBLE, POSSIBLE AVEC RÉSERVES, IMPOSSIBLE), les mesures, les alertes et le compte rendu."""
    from ..calcul import calculer
    from ..georef import Georef
    from ..trace import Trace
    if not morceaux:
        raise ErreurOutil("Décrivez le tracé : au moins un morceau [longueur, rayon].")
    ms = []
    for m in morceaux:
        if isinstance(m, (list, tuple)) and len(m) == 3 and str(m[0]).lower() == "angle":
            R, dev = float(m[1]), float(m[2])
            if R == 0 or dev == 0:
                raise ErreurOutil(f"Rayon ou déviation nuls dans le morceau {m}.")
            if R < 0 < dev:
                raise ErreurOutil(f"Morceau {m} contradictoire : dans la forme [\"angle\", rayon, déviation], le sens "
                                  "est donné par la déviation (positive à gauche, négative à droite) ; écrivez "
                                  f"[\"angle\", {abs(R):g}, {-dev:g}] pour un virage à droite, ou [\"angle\", "
                                  f"{abs(R):g}, {dev:g}] pour un virage à gauche.")
            ms.append(("angle", abs(R), dev))
        elif isinstance(m, (list, tuple)) and len(m) == 2:
            L, R = float(m[0]), float(m[1])
            if L <= 0:
                raise ErreurOutil(f"Longueur nulle ou négative dans le morceau {m}.")
            ms.append((L, R or None))
        else:
            raise ErreurOutil(f"Morceau illisible : {m} (attendu [longueur, rayon] ou [\"angle\", rayon, déviation]).")
    veh = _vehicule(vehicule)
    trace = Trace.depuis_morceaux(float(x0), float(y0), float(cap_deg), ms, nom="tracé MCP")
    echelle = 1.0
    if systeme:
        geo = Georef(systeme)
        echelle = geo.echelle(float(x0), float(y0))
    res = calculer(veh, trace, style=_conduite(conduite), echelle=echelle, systeme=systeme or None)
    return _resume(res)


def calculer_dxf(chemin: str, vehicules: list[str], dossier_sortie: str = "", calque: str = "",
                 rayon_raccord: Optional[float] = None, systeme: str = "auto", conduite: str = "normal",
                 inverser: bool = False, formats: Optional[list[str]] = None, ecraser: bool = False) -> dict:
    """Épures des tracés d'un DXF (polylignes du milieu de l'essieu avant, calque GIR_AXE conseillé ; sinon calques
    contenant GIR ou AXE), pour un ou plusieurs véhicules, et fichiers écrits : copie du DXF avec l'épure, KML, GeoJSON,
    projet JSON, compte rendu TXT (« <nom> - giration.* »). ``dossier_sortie`` : vide = dossier du DXF.
    ``rayon_raccord`` : rayon (m) des angles vifs entre deux droites. ``systeme`` : auto, L93, CC42…CC50 ou local.
    Aucun fichier existant n'est remplacé sans ``ecraser=True``."""
    from ..cli import traiter_dxf
    p = chemin_entree(chemin, (".dxf",))
    if not vehicules:
        raise ErreurOutil("Indiquez au moins un véhicule.")
    vs = [_vehicule(v) for v in vehicules]
    fmts = tuple(formats) if formats else FORMATS
    inconnus = [f for f in fmts if f not in FORMATS]
    if inconnus:
        raise ErreurOutil(f"Format(s) inconnu(s) : {', '.join(inconnus)} (possibles : {', '.join(FORMATS)}).")
    dossier = _dossier(dossier_sortie) if dossier_sortie else p.parent
    base = dossier / f"{p.stem} - giration"
    fichiers_sortie([base.with_suffix("." + f) for f in fmts], ecraser)
    journal: list[str] = []
    sys_ = None if systeme == "local" else systeme
    resultats = traiter_dxf(p, vs, calque=calque or None, rayon_raccord=rayon_raccord, systeme=sys_,
                            style=_conduite(conduite), sortie=dossier, inverser=inverser, formats=fmts,
                            journal=journal.append)
    ecrits = [str(base.with_suffix("." + f)) for f in fmts if base.with_suffix("." + f).exists()]
    return {"dxf": str(p), "resultats": [_resume(r) for r in resultats], "fichiers": ecrits,
            "journal": "\n".join(journal).strip()}


# ---------------------------------------------------------------------------------------------------- plan du projet
def lire_plan_dxf(chemin: str, systeme: str = "") -> dict:
    """Plan DXF d'un projet (COVADIS, AutoCAD) en Lambert-93 ou zone CC : système détecté (ou imposé par
    ``systeme``), méthode de calage, objets écartés (cartouche…), emprise en Lambert-93, et calques avec le contrôle
    que Giration propose d'après leur nom (bordure basse, bordure haute ou mur, bordure franchissable, ou fond)."""
    from ..plan_dxf import calques, lire_plan, proposer_type
    from ..projections import SYSTEMES
    p = chemin_entree(chemin, (".dxf",))
    plan = lire_plan(p, systeme or None)
    return {"dxf": str(p), "systeme": plan.systeme, "systeme_nom": SYSTEMES[plan.systeme].nom,
            "calage": plan.methode, "objets_ecartes": plan.ecartes, "emprise_l93": list(plan.emprise),
            "calques": [{"nom": c.nom, "objets": c.objets, "longueur_m": c.longueur, "controle_propose": proposer_type(c.nom)}
                        for c in calques(plan)]}


def controler_trajet_sur_plan(chemin: str, vehicule: str, calque_trajet: str = "",
                              controles: Optional[dict[str, str]] = None, rayon_raccord: Optional[float] = None,
                              conduite: str = "normal", inverser: bool = False, systeme: str = "") -> dict:
    """Contrôle d'un trajet dessiné dans le plan DXF du projet contre ses bordures et obstacles. Le trajet (milieu de
    l'essieu avant) est une polyligne du calque ``calque_trajet`` (vide : calques contenant GIR ou AXE). ``controles`` :
    {calque: « bordure » | « obstacle » | « franchissable » | « fond »} ; absent = contrôles proposés d'après les noms
    (voir lire_plan_dxf). Rend, pour chaque trajet, le verdict qui tient compte des conflits (bordure basse franchie
    par les roues, caisse contre une bordure haute ou un mur : impossible ; bordure franchissable : réserve), les
    conflits (calque, dépassement, point en Lambert-93) et le calcul du véhicule."""
    from ..calcul import calculer
    from ..exports.reprojection import changement
    from ..georef import Georef
    from ..gui.contraintes import controler_contraintes
    from ..lecture_dxf import lire_dxf
    from ..plan_dxf import calques, lire_plan, proposer_type, vers_contraintes
    from ..trace import Trace
    p = chemin_entree(chemin, (".dxf",))
    veh = _vehicule(vehicule)
    plan = lire_plan(p, systeme or None)
    noms = [c.nom for c in calques(plan)]
    ouvertes = [q for q in lire_dxf(p).polylignes if not q.fermee and len(q.points) >= 2]
    if calque_trajet:
        polys = [q for q in ouvertes if q.calque.lower() == calque_trajet.lower()]
    else:
        polys = [q for q in ouvertes if "GIR" in q.calque.upper() or "AXE" in q.calque.upper()]
    if not polys:
        raise ErreurOutil("Aucun trajet trouvé" + (f" sur le calque « {calque_trajet} »" if calque_trajet else
                          " (calques contenant GIR ou AXE)") + " : dessinez le trajet du milieu de l’essieu avant en "
                          "polyligne, ou indiquez calque_trajet.")
    calques_trajet = {q.calque for q in polys}
    if controles is None:
        types = {n: proposer_type(n) for n in noms}
    else:
        inconnus = [c for c in controles if c not in noms]
        if inconnus:
            raise ErreurOutil(f"Calque(s) absent(s) du plan : {', '.join(inconnus)}.")
        mauvais = {c: t for c, t in controles.items() if t not in ("bordure", "obstacle", "franchissable", "fond", None)}
        if mauvais:
            raise ErreurOutil(f"Contrôle inconnu : {mauvais} (bordure, obstacle, franchissable ou fond).")
        types = {c: (None if t == "fond" else t) for c, t in controles.items()}
    types = {c: t for c, t in types.items() if t and c not in calques_trajet}
    contraintes = vers_contraintes(plan, types)
    ch = changement("L93", source=plan.systeme)
    geo = Georef("L93")
    trajets = []
    for q in polys:
        pts = q.points if ch.identite else [ch.point(x, y) for x, y in q.points]
        try:
            trace = Trace.depuis_polyligne(pts, q.renflements, rayon_raccord=rayon_raccord, nom=f"{q.calque} #{q.poignee}")
        except ValueError as exc:
            raise ErreurOutil(f"Trajet {q.calque} #{q.poignee} : {exc} Indiquez rayon_raccord pour raccorder les "
                              "angles vifs.") from exc
        if inverser:
            trace = trace.inverse()
        x0, y0, _ = trace.depart
        res = calculer(veh, trace, style=_conduite(conduite), echelle=geo.echelle(x0, y0), systeme="L93")
        axe = np.column_stack([res.sim.x, res.sim.y])
        conflits = controler_contraintes(contraintes, res.enveloppes.roues, res.enveloppes.carrosserie, axe)
        if any(k.grave for k in conflits) or not res.faisable:
            verdict = "IMPOSSIBLE"
        elif conflits or res.verdict() != "POSSIBLE":
            verdict = "POSSIBLE AVEC RÉSERVES"
        else:
            verdict = "POSSIBLE"
        trajets.append({
            "trajet": trace.nom, "verdict": verdict,
            "conflits": [{"type": k.type, "grave": k.grave, "message": k.message(), "calque":
                          contraintes[k.indice].get("calque"), "depassement_m": k.depassement, "traverse": k.traverse,
                          "x_l93": k.x, "y_l93": k.y} for k in conflits],
            "calcul": _resume(res)})
    return {"dxf": str(p), "systeme": plan.systeme, "vehicule": veh.id,
            "calques_controles": {c: t for c, t in sorted(types.items())},
            "contraintes": len(contraintes), "trajets": trajets}


# ---------------------------------------------------------------------------------------------------- moteur
def valider_moteur() -> dict:
    """Contrôles de précision du moteur de calcul (cas de référence du CERTU et solutions exactes) : réussite et
    compte rendu."""
    from ..validation import executer
    ok, texte = executer()
    return {"reussi": bool(ok), "compte_rendu": texte}


OUTILS = [vehicules, fiche_vehicule, calculer_trace, calculer_dxf, lire_plan_dxf, controler_trajet_sur_plan,
          valider_moteur]

from .fenetre import OUTILS_FENETRE  # noqa: E402 — pilotage direct de la fenêtre ouverte (pont local)

OUTILS += OUTILS_FENETRE
