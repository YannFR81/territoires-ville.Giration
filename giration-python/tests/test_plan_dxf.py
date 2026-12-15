"""Import d'un plan DXF de projet (AutoCAD, COVADIS) : lecture, calage, calques, bordures pour le contrôle.

Cas d'usage : carrefour encore à l'état de projet, absent de la photo aérienne. Le plan est lu en Lambert-93 ou dans
la zone CC du lieu, converti dans le plan de calcul (Lambert-93), et les calques choisis deviennent des bordures
basses, bordures franchissables ou bordures hautes / murs, contrôlées comme celles relevées sur la photo.
"""
import math

import ezdxf
import numpy as np
import pytest

from giration.calcul import calculer
from giration.exports.reprojection import changement
from giration.gui.contraintes import controler_contraintes, valide
from giration.gui.modele import Projet, projet_vide
from giration.plan_dxf import (PlanNonGeoreference, SOURCE, calques, lire_plan, proposer_type, vers_contraintes)
from giration.trace import Trace
from giration.vehicule import Bibliotheque

# Garrevaques (Tarn), carrefour RD 45 : coordonnées CC44 du projet
X0, Y0 = 1_619_790.0, 3_142_730.0


def _plan_cc44(chemin, unites=6):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = unites
    msp = doc.modelspace()
    for nom, couleur in (("BORDURE_I1", 7), ("ILOT", 30), ("MUR", 1), ("AXE", 1), ("FOSSE", 3)):
        doc.layers.add(nom, color=couleur)
    # bordure en deux segments bout à bout (à recoller) puis un arc (renflement)
    msp.add_line((X0, Y0), (X0 + 10, Y0), dxfattribs={"layer": "BORDURE_I1"})
    msp.add_lwpolyline([(X0 + 10, Y0, 0, 0, 1.0), (X0 + 20, Y0)], format="xyseb",
                       dxfattribs={"layer": "BORDURE_I1"})                      # demi-cercle de rayon 5 m
    # îlot fermé
    msp.add_lwpolyline([(X0, Y0 + 20), (X0 + 8, Y0 + 20), (X0 + 8, Y0 + 22), (X0, Y0 + 22)], close=True,
                       dxfattribs={"layer": "ILOT"})
    msp.add_line((X0 - 5, Y0 + 40), (X0 + 25, Y0 + 40), dxfattribs={"layer": "MUR"})
    msp.add_line((X0 - 30, Y0 + 10), (X0 + 50, Y0 + 10), dxfattribs={"layer": "AXE"})
    msp.add_circle((X0 + 30, Y0 + 30), 2.0, dxfattribs={"layer": "FOSSE"})
    msp.add_text("RD 45", dxfattribs={"layer": "AXE", "insert": (X0, Y0 + 12)})  # textes ignorés
    # bloc inséré : une ligne de bordure dans un bloc (cas des blocs COVADIS)
    blk = doc.blocks.new("BORD_BLOC")
    blk.add_line((0, 0), (4, 0), dxfattribs={"layer": "BORDURE_I1"})
    msp.add_blockref("BORD_BLOC", (X0, Y0 - 15), dxfattribs={"layer": "0"})
    doc.saveas(chemin)
    return chemin


@pytest.fixture()
def plan(tmp_path):
    return lire_plan(_plan_cc44(tmp_path / "projet_cc44.dxf"))


def test_systeme_detecte_et_conversion_lambert93(plan):
    assert plan.systeme == "CC44"
    ch = changement("L93", source="CC44")
    attendu = ch.point(X0, Y0)
    ligne = next(l for l in plan.lignes if l.calque == "BORDURE_I1" and np.allclose(l.points[0], attendu, atol=0.01))
    assert np.allclose(ligne.points[0], attendu, atol=0.001)                 # au millimètre
    xmin, ymin, xmax, ymax = plan.emprise
    assert 600_000 < xmin < xmax < 700_000 and 6_200_000 < ymin < ymax < 6_400_000


def test_arcs_discretises(plan):
    ch = changement("L93", source="CC44")
    cx, cy = ch.point(X0 + 15, Y0)
    arc = [l for l in plan.lignes if l.calque == "BORDURE_I1" and len(l.points) > 4]
    assert arc, "l'arc de la polyligne doit être discrétisé"
    d = np.hypot(arc[0].points[:, 0] - cx, arc[0].points[:, 1] - cy)
    assert np.all(np.abs(d - 5.0) < 0.03)                                    # flèche ≤ 2 cm (+ conversion)


def test_calques_blocs_et_textes(plan):
    noms = {c.nom: c for c in calques(plan)}
    assert set(noms) == {"BORDURE_I1", "ILOT", "MUR", "AXE", "FOSSE"}         # pas de calque pour le texte
    assert noms["BORDURE_I1"].objets == 3                                     # 2 éléments + la ligne du bloc
    assert noms["ILOT"].objets == 1 and noms["ILOT"].longueur == pytest.approx(20.0, abs=0.01)
    assert noms["MUR"].couleur == (255, 0, 0)


def test_unites_et_plan_non_georeference(tmp_path):
    with pytest.raises(ValueError, match="mètres"):
        lire_plan(_plan_cc44(tmp_path / "pieds.dxf", unites=2))
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "BORDURE"})
    doc.saveas(tmp_path / "local.dxf")
    with pytest.raises(PlanNonGeoreference):
        lire_plan(tmp_path / "local.dxf")
    # système imposé par l'utilisateur (plan déjà en Lambert-93 mais mal détecté, par exemple)
    with pytest.raises(PlanNonGeoreference):
        lire_plan(tmp_path / "local.dxf", systeme="L93")                      # coordonnées hors de la France


@pytest.mark.parametrize("nom, attendu", [
    ("BORDURE_I1", "bordure"), ("Bordures T2", "bordure"), ("ILOT", "bordure"), ("TROTTOIR", "bordure"),
    ("GIR_BORDURES", "bordure"), ("GIR_BORDURES_FRANCHISSABLES", "franchissable"), ("BATEAU", "franchissable"),
    ("BORDURE_FRANCHISSABLE", "franchissable"), ("MUR", "obstacle"), ("GIR_OBSTACLES", "obstacle"),
    ("BATI", "obstacle"), ("POTEAU", "obstacle"), ("GLISSIERE", "obstacle"),
    ("AXE", None), ("BORD_CHAUSSEE_EXISTANT", None), ("TEXTES", None), ("0", None), ("CHAUSSEE_NEUVE", None),
    # habillage ou démolition : fond, même si le nom cite une bordure (relecture Antigravity, plan de Garrevaques)
    ("BORDURE_I1_ET_MARQUAGES", None), ("TROTTOIR_HACHURES", None), ("BORDURE_TEXTE", None), ("COTES", None),
    ("MUR_A_DEMOLIR", None), ("BORDURE_DEPOSE", None),
    # mots entiers : pas de faux positifs
    ("BORNAGE", None), ("MATERIAUX", None), ("COMPILE", None), ("MURIER", None), ("BATIMENT", "obstacle"),
    ("MUR_EXISTANT", "obstacle"), ("MURET", "obstacle"), ("BORNE_INCENDIE", "obstacle"), ("GBA", "obstacle"),
    ("PILE_PONT", "obstacle"), ("MAT_ECLAIRAGE", "obstacle"),
    # bordures normalisées : A1, A2 franchissables ; T, I, P, CS non
    ("BORD_A2", "franchissable"), ("BORD-T2", "bordure"), ("BORD_CS1", "bordure"), ("TPC", "bordure"),
    ("TERRE-PLEIN", "bordure"),
    # relecture Vibe (décisions YannFR81)
    ("POTEAUX", "obstacle"), ("CANDELABRES", "obstacle"), ("LAMPADAIRES", "obstacle"), ("ARBRES", "obstacle"),
    ("SEPARATEUR_DE_VOIES", "obstacle"), ("MOBILIER_URBAIN", "obstacle"), ("BARRIERE_DE_SECURITE", "obstacle"),
    ("BORDURE_COTE_DROIT", "bordure"), ("BORDURE_COTE_DROITE", "bordure"), ("COTE_GAUCHE", None),
    ("COTE_DROIT", None), ("COTATION", None), ("BORDURE_COTES", None),
    ("BORDURE_BAISSEE", "franchissable"), ("PASSAGE_PMR", "franchissable"), ("RAMPE_PMR", "franchissable"),
    ("BORD_CC1", "franchissable"), ("CANIVEAU", "franchissable"), ("BORD_A1", "franchissable"),
    # bordure-caniveau : la bordure l'emporte (décision YannFR81), sauf bordure franchissable
    ("BORDURE_CANIVEAU", "bordure"), ("BORDURES-CANIVEAUX", "bordure"), ("BORD_T2_CC2", "bordure"),
    ("BORD_CS1_CC1", "bordure"), ("BORD_A2_CC2", "franchissable"), ("BORDURE_CANIVEAU_FRANCHISSABLE", "franchissable"),
    ("CANIVEAU_CC1", "franchissable"),
])
def test_proposer_type(nom, attendu):
    assert proposer_type(nom) == attendu


def test_objet_tire_jusqu_a_l_origine_ecarte(tmp_path):
    """Un trait qui part du projet et finit à l'origine (cartouche) est écarté : il fausserait l'emprise."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((X0, Y0), (X0 + 10, Y0), dxfattribs={"layer": "BORDURE"})
    msp.add_line((X0 + 10, Y0), (0, 0), dxfattribs={"layer": "CARTOUCHE"})
    msp.add_lwpolyline([(0, 0), (400, 0), (400, 280)], dxfattribs={"layer": "CARTOUCHE"})
    doc.saveas(tmp_path / "trait.dxf")
    p = lire_plan(tmp_path / "trait.dxf")
    assert p.ecartes == 2 and {l.calque for l in p.lignes} == {"BORDURE"}
    xmin, ymin, xmax, ymax = p.emprise
    assert xmax - xmin < 11 and ymax - ymin < 1


def test_objet_a_plus_de_5_km_ecarte(tmp_path):
    """Une légende dessinée en vraies coordonnées à 8 km du carrefour est écartée ; ce qui est à 1 km reste."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for k in range(3):
        msp.add_line((X0 + 10 * k, Y0), (X0 + 10 * k + 8, Y0), dxfattribs={"layer": "BORDURE"})
    msp.add_line((X0 + 1000, Y0), (X0 + 1010, Y0), dxfattribs={"layer": "BORDURE"})
    msp.add_lwpolyline([(X0 + 8000, Y0), (X0 + 8100, Y0), (X0 + 8100, Y0 + 50)], dxfattribs={"layer": "LEGENDE"})
    doc.saveas(tmp_path / "legende.dxf")
    p = lire_plan(tmp_path / "legende.dxf")
    assert p.ecartes == 1 and {l.calque for l in p.lignes} == {"BORDURE"} and p.objets["BORDURE"] == 4


def test_recollage_sans_grille(tmp_path):
    """Deux extrémités à 1 mm de part et d'autre d'une ligne de la grille de 5 mm sont recollées, et les sommets
    intermédiaires ne bougent pas."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    x = X0 + 0.0074                                    # 7,4 mm et 8,4 mm : de part et d'autre de 7,5 mm
    msp.add_lwpolyline([(X0 - 10, Y0), (X0 - 5, Y0 + 0.0123), (x, Y0)], dxfattribs={"layer": "BORDURE"})
    msp.add_line((x + 0.001, Y0), (X0 + 10, Y0), dxfattribs={"layer": "BORDURE"})
    doc.saveas(tmp_path / "recollage.dxf")
    p = lire_plan(tmp_path / "recollage.dxf", systeme="CC44")
    cs = vers_contraintes(p, {"BORDURE": "bordure"})
    assert len(cs) == 1 and len(cs[0]["points"]) == 4
    milieu = changement("L93", source="CC44").point(X0 - 5, Y0 + 0.0123)
    assert min(math.dist(milieu, q) for q in cs[0]["points"]) < 0.0005


def test_morceau_court_du_plan_portee_limitee(tmp_path):
    """Un tiret de 0,5 m d'un calque de bordure n'a pas derrière lui une bande interdite de 8 m : quand les roues le
    recouvrent largement, le dépassement mesuré reste de l'ordre de sa longueur (1 m au plus)."""
    from shapely.geometry import LineString as LS
    x0, y0 = changement("L93", source="CC44").point(X0, Y0)
    c = {"type": "bordure", "points": [(x0, y0), (x0 + 0.5, y0)], "ferme": False, "source": SOURCE}
    axe = np.array([(x0 - 20, y0 + 6), (x0 + 20, y0 + 6)])                   # le véhicule roule au nord
    roues = LS([(x0 - 20, y0 - 2), (x0 + 20, y0 - 2)]).buffer(2.3, cap_style="flat")   # de y0 + 0,3 à y0 - 4,3
    k = controler_contraintes([c], roues, roues, axe)
    assert k and k[0].depassement <= 1.05
    k = controler_contraintes([dict(c, source=None)], roues, roues, axe)     # bordure relevée sur la photo : 8 m
    assert k and k[0].depassement > 4


def test_vers_contraintes(plan):
    cs = vers_contraintes(plan, {"BORDURE_I1": "bordure", "ILOT": "bordure", "MUR": "obstacle"})
    assert all(valide(c) and c["source"] == SOURCE for c in cs)
    par_calque = {}
    for c in cs:
        par_calque.setdefault(c["calque"], []).append(c)
    assert set(par_calque) == {"BORDURE_I1", "ILOT", "MUR"}                  # AXE et FOSSE : fond seulement
    # les deux segments bout à bout et l'arc sont recollés en une polyligne ; la ligne du bloc reste à part
    assert len(par_calque["BORDURE_I1"]) == 2
    longue = max(par_calque["BORDURE_I1"], key=lambda c: len(c["points"]))
    L = sum(math.dist(longue["points"][i], longue["points"][i + 1]) for i in range(len(longue["points"]) - 1))
    assert L == pytest.approx(10 + 5 * math.pi, abs=0.05)
    assert par_calque["ILOT"][0]["ferme"] and par_calque["MUR"][0]["type"] == "obstacle"
    assert vers_contraintes(plan, {}) == []


def test_conflit_avec_une_bordure_du_plan(tmp_path):
    """Semi-remorque qui tourne à droite (R 12 m) ; bordure du coin intérieur dessinée dans un plan CC44 à 2,5 m à
    l'intérieur du trajet : la remorque coupe le virage et ses roues franchissent la bordure → impossible."""
    ch = changement("CC44", source="L93")
    x0, y0 = changement("L93", source="CC44").point(X0, Y0)
    veh = Bibliotheque().get("articule-tracteur-4x2-semi-standard-1360")
    tr = Trace.depuis_morceaux(x0, y0, 0, [(30, None), ("angle", -12, -90), (30, None)])
    res = calculer(veh, tr)
    # coin intérieur : arc de rayon 9,5 m autour du centre du virage, dessiné dans le plan CC44
    cx, cy = x0 + 30, y0 - 12
    arc_l93 = [(cx + 9.5 * math.cos(a), cy + 9.5 * math.sin(a)) for a in np.linspace(math.pi / 2, 0, 25)]
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    doc.modelspace().add_lwpolyline([ch.point(*p) for p in arc_l93], dxfattribs={"layer": "BORDURE_I1"})
    doc.saveas(tmp_path / "coin.dxf")
    plan = lire_plan(tmp_path / "coin.dxf")
    cs = vers_contraintes(plan, {"BORDURE_I1": "bordure"})
    axe = np.column_stack([res.sim.x, res.sim.y])
    k = controler_contraintes(cs, res.enveloppes.roues, res.enveloppes.carrosserie, axe)
    assert k and k[0].type == "bordure" and k[0].grave and k[0].depassement > 0.5


def test_projet_garde_le_plan(tmp_path):
    p = projet_vide("certu-camion-semi-remorque")
    p.plan_dxf = {"chemin": str(tmp_path / "projet_cc44.dxf"), "systeme": "CC44", "masques": ["AXE"],
                  "types": {"BORDURE_I1": "bordure"}}
    p.enregistrer(tmp_path / "e.giration")
    q = Projet.ouvrir(tmp_path / "e.giration")
    assert q.plan_dxf == p.plan_dxf
    # projet de la version 1.3.0, sans plan : toujours lisible
    d = p.en_dict()
    del d["plan_dxf"]
    assert Projet.depuis_dict(d).plan_dxf is None
