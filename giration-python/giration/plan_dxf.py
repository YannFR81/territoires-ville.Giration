"""Plan DXF d'un projet (AutoCAD, COVADIS) affiché sous l'épure et contrôlé comme des bordures relevées.

Giration 3.3 (CERTU) importait le plan du projet en fond ; le portage Python ne travaillait que sur la photo aérienne,
inutilisable pour un carrefour qui n'existe pas encore. Ce module lit le plan, sans dépendance à Qt :

- **lecture** : lignes, polylignes (avec leurs arcs), arcs, cercles, ellipses, splines, y compris dans les blocs
  insérés ; les textes, cotes, hachures et images sont ignorés. Les courbes sont discrétisées (flèche ≤ 1 cm) ;
- **calage** : plan en Lambert-93 ou dans une zone CC (CC42 à CC50, COVADIS dans le Tarn : CC44), détectée d'après
  les coordonnées ou imposée ; tout est converti dans le plan de calcul de Giration (Lambert-93). La conversion se
  fait par la similitude locale de la projection quand l'écart avec la conversion exacte reste sous le millimètre
  sur toute l'emprise (cas d'un carrefour), sinon point par point ;
- **calques** : nom, couleur, nombre d'objets et longueur, pour choisir lesquels sont contrôlés ;
- **contraintes** : les calques choisis deviennent des bordures basses, bordures franchissables ou bordures hautes /
  murs (``gui.contraintes``), contrôlées exactement comme celles dessinées sur la photo. Les segments bout à bout
  sont recollés en polylignes ; un contour refermé devient un îlot (contour fermé).

Les objets dont les coordonnées sortent du système du plan (cartouche dessiné à l'origine, par exemple) sont écartés
et comptés.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import numpy as np

from .projections import SYSTEMES, detecter_systeme

SOURCE = "plan-dxf"                  # marque des contraintes venues du plan (remplacées à chaque import)
FLECHE = 0.01                        # m : écart maximal entre une courbe et sa discrétisation
TOLERANCE_JONCTION = 0.005           # m : deux extrémités plus proches sont recollées
LONGUEUR_MIN = 0.05                  # m : en deçà, un morceau de bordure est négligé
PROFONDEUR_BLOCS = 6
TYPES_LUS = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"}
UNITES_REFUSEES = {1: "pouces", 2: "pieds", 4: "millimètres", 5: "centimètres", 14: "décimètres"}

# Calques reconnus d'après leur nom (sans accents, en majuscules, « _ - . » changés en espaces). Un calque d'habillage
# (marquage, hachures, textes, cotes) ou d'objets à démolir reste un fond, même s'il nomme aussi une bordure
# (« BORDURE_I1_ET_MARQUAGES ») ; sinon le premier motif trouvé l'emporte, dans cet ordre. Bordures normalisées
# (NF P98-340) : A1, A2 franchissables ; T (trottoir), I (îlot), P, CS non franchissables par les roues ; caniveaux
# (CC) franchissables par défaut (relecture Vibe, décision YannFR81). « COTE GAUCHE / DROITE » n'est pas une cotation.
EXCLUS = (r"MARQUAG|HACHUR|TEXTE|\bTXT\b|COTATION|\bCOTES?\b(?!\s+(GAUCHES?|DROITE?S?|HAUT|BAS)\b)|ETIQUET|DEMOL|"
          r"DEPOSE|\bSUPPR")
MOTIFS = (
    ("franchissable", r"FRANCH|BATEAU|ABAISS|\bBAISS\w*\b|\bPMR\b|\bRAMPES?\b|CANIVEAU|"
                      r"\bBORD\w*\b.*\b(A[12]|CC\d)\b"),
    ("obstacle", r"\bMUR(S|ET|ETS|ETTE|ETTES)?\b|\bBATI(S|MENTS?)?\b|OBSTACLE|POTEAU|CANDELABRE|LAMPADAIRE|"
                 r"\bMATS?\b|\bBORNES?\b|CLOTURE|GLISSIERE|BARRIERE|\bGBA\b|\bDBA\b|FACADE|\bPILES?\b|PORTIQUE|"
                 r"\bARBRES?\b|\bMOBILIER\b|\bSEPARATEURS?\b"),
    ("bordure", r"BORDURE|\bBORD\w*\b.*\b(T|I|P|CS)\d\b|ILOT|TROTTOIR|TERRE PLEIN|\bTPC\b"),
)
# Bordure-caniveau (T2 + CC2, CS1 + CC1…) : la bordure l'emporte sur le caniveau, sauf bordure franchissable.
CANIVEAU = r"CANIVEAU|\bCC\d\b"
BORDURE_NON_FRANCHISSABLE = r"BORDURE|\bBORD\w*\b.*\b(T|I|P|CS)\d\b"
FRANCHISSABLE_EXPLICITE = r"FRANCH|BATEAU|ABAISS|\bBAISS\w*\b|\bA[12]\b"
DISTANCE_MAX = 5000.0               # m : un objet plus loin du centre du plan est écarté (légende à côté du plan…)


class PlanNonGeoreference(ValueError):
    """Les coordonnées du plan ne sont ni en Lambert-93 ni dans une zone CC."""


@dataclass
class Ligne:
    calque: str
    couleur: tuple[int, int, int]
    points: np.ndarray               # (n, 2) dans le plan de calcul (Lambert-93), en mètres
    ferme: bool = False


@dataclass
class Calque:
    nom: str
    couleur: tuple[int, int, int]
    objets: int
    longueur: float


@dataclass
class PlanDXF:
    chemin: Path
    systeme: str                     # système des coordonnées du fichier : « L93 », « CC44 »…
    lignes: list[Ligne]
    objets: dict = field(default_factory=dict)       # calque → nombre d'objets du fichier
    ecartes: int = 0                 # objets hors du système (cartouche à l'origine…)
    methode: str = ""                # « similitude locale » ou « point par point »

    @property
    def emprise(self) -> tuple[float, float, float, float]:
        if not self.lignes:
            raise ValueError("Le plan ne contient aucun objet lu.")
        tous = np.vstack([l.points for l in self.lignes])
        return float(tous[:, 0].min()), float(tous[:, 1].min()), float(tous[:, 0].max()), float(tous[:, 1].max())

    @property
    def centre(self) -> tuple[float, float]:
        xmin, ymin, xmax, ymax = self.emprise
        return (xmin + xmax) / 2, (ymin + ymax) / 2


# ---------------------------------------------------------------------------------------------------- lecture
def _couleur(e, doc, parent=None) -> tuple[int, int, int]:
    from ezdxf import colors
    if e.dxf.hasattr("true_color"):
        return tuple(colors.int2rgb(e.dxf.true_color))
    aci = e.dxf.get("color", 256)
    if aci == 0 and parent is not None:                       # DUBLOC
        return _couleur(parent, doc)
    if aci in (0, 256):                                       # DUCALQUE
        if e.dxf.layer not in doc.layers:
            return (255, 255, 255)
        calque = doc.layers.get(e.dxf.layer)
        if calque.has_dxf_attrib("true_color"):
            return tuple(colors.int2rgb(calque.dxf.true_color))
        aci = abs(calque.color) or 7
    return tuple(colors.aci2rgb(aci if 1 <= aci <= 255 else 7))


def _morceaux(e) -> list[tuple[np.ndarray, bool]]:
    """Polylignes (x, y) d'une entité dessinée, courbes discrétisées ; (points, fermé)."""
    from ezdxf import path
    try:
        p = path.make_path(e)
    except (TypeError, ValueError):
        return []
    res = []
    for sp in p.sub_paths():
        pts = np.array([(v.x, v.y) for v in sp.flattening(FLECHE, segments=4)], dtype=float)
        if len(pts) < 2:
            continue
        ferme = bool(sp.is_closed) or (len(pts) > 3 and math.dist(pts[0], pts[-1]) < 1e-6)
        if e.dxftype() in ("CIRCLE",) or (e.dxftype() == "LWPOLYLINE" and e.closed) \
                or (e.dxftype() == "POLYLINE" and e.is_closed):
            ferme = True
        if ferme and len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6:
            pts = pts[:-1]
        res.append((pts, ferme))
    return res


def _entites(conteneur, doc, profondeur=0, parent=None):
    """(entité, calque effectif, couleur) des objets dessinés, blocs développés."""
    for e in conteneur:
        t = e.dxftype()
        if t == "INSERT" and profondeur < PROFONDEUR_BLOCS:
            try:
                virtuelles = list(e.virtual_entities())
            except Exception:                                      # bloc non uniforme ou défectueux : ignoré
                continue
            for v in virtuelles:
                if v.dxf.layer == "0":                             # objets du calque 0 : calque de l'insertion
                    v.dxf.layer = e.dxf.layer
            yield from _entites(virtuelles, doc, profondeur + 1, e)
        elif t in TYPES_LUS:
            yield e, e.dxf.layer, _couleur(e, doc, parent)


def _systeme_du_plan(echantillon: np.ndarray, impose: Optional[str]) -> str:
    if impose:
        if impose not in SYSTEMES:
            raise ValueError(f"Système inconnu : {impose}")
        x, y = np.median(echantillon, axis=0)
        if detecter_systeme(float(x), float(y)) != impose:
            raise PlanNonGeoreference(f"Les coordonnées du plan ne sont pas en {SYSTEMES[impose].nom} "
                                      f"(milieu du dessin : X = {x:.0f}, Y = {y:.0f}).")
        return impose
    x, y = np.median(echantillon, axis=0)
    s = detecter_systeme(float(x), float(y))
    if s is None:
        raise PlanNonGeoreference(
            f"Le plan n’est ni en Lambert-93 ni dans une zone CC (milieu du dessin : X = {x:.0f}, Y = {y:.0f}). "
            "Giration a besoin d’un plan géoréférencé pour le placer sous l’épure : dans COVADIS ou AutoCAD, "
            "enregistrez-le en coordonnées Lambert-93 ou CC.")
    return s


def _convertisseur(systeme: str, emprise: tuple):
    """Fonction (n, 2) → (n, 2) vers Lambert-93, et libellé de la méthode."""
    from .exports.reprojection import changement
    ch = changement("L93", source=systeme)
    if ch.identite:
        return (lambda a: a), "aucune conversion (plan en Lambert-93)"
    xmin, ymin, xmax, ymax = emprise
    xc, yc = (xmin + xmax) / 2, (ymin + ymax) / 2
    X, Y, k, rot = ch.similitude(xc, yc)
    c, s = k * math.cos(rot), k * math.sin(rot)

    def simil(a):
        d = a - [xc, yc]
        return np.column_stack([X + c * d[:, 0] - s * d[:, 1], Y + s * d[:, 0] + c * d[:, 1]])
    coins = np.array([(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xc, yc)], dtype=float)
    exacts = np.array([ch.point(x, y) for x, y in coins])
    if float(np.max(np.hypot(*(simil(coins) - exacts).T))) < 0.001:
        return simil, f"similitude locale {systeme} → Lambert-93 (écart < 1 mm sur l'emprise)"
    return (lambda a: np.array([ch.point(x, y) for x, y in a]).reshape(-1, 2)), \
        f"conversion exacte point par point {systeme} → Lambert-93"


def lire_plan(chemin: Union[str, Path], systeme: Optional[str] = None) -> PlanDXF:
    """Lit un plan DXF et le convertit dans le plan de calcul (Lambert-93). ``systeme`` : « L93 », « CC44 »… pour
    l'imposer ; sinon il est déduit des coordonnées. Lève ``PlanNonGeoreference`` si le plan est en repère local."""
    import ezdxf
    from ezdxf import recover
    chemin = Path(chemin)
    try:
        doc = ezdxf.readfile(str(chemin))
    except ezdxf.DXFStructureError:
        doc, _audit = recover.readfile(str(chemin))
    unites = doc.header.get("$INSUNITS", 0)
    if unites in UNITES_REFUSEES:
        raise ValueError(f"Le plan est en {UNITES_REFUSEES[unites]} : Giration attend un plan en mètres "
                         "(commande UNITES d’AutoCAD, puis MISE À L’ÉCHELLE).")
    bruts, objets = [], {}
    for e, calque, couleur in _entites(doc.modelspace(), doc):
        morceaux = _morceaux(e)
        if morceaux:
            bruts.append((calque, couleur, morceaux))
    if not bruts:
        raise ValueError("Le plan ne contient ni ligne, ni polyligne, ni arc dans l’espace objet.")
    echantillon = np.array([m[0][0] for _c, _k, ms in bruts for m in ms])
    systeme = _systeme_du_plan(echantillon, systeme)
    xm, ym = np.median(echantillon, axis=0)
    gardes, ecartes = [], 0
    for calque, couleur, ms in bruts:
        pts = np.vstack([p for p, _f in ms])
        (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)  # zones rectangulaires : les deux coins suffisent
        if detecter_systeme(float(x0), float(y0)) != systeme or detecter_systeme(float(x1), float(y1)) != systeme \
                or math.hypot((x0 + x1) / 2 - xm, (y0 + y1) / 2 - ym) > DISTANCE_MAX:
            # objet hors du système, même en partie (cartouche à l'origine, trait tiré jusqu'à l'origine…), ou
            # loin du centre du plan (légende, cartouche dessinés à côté en vraies coordonnées)
            ecartes += 1
            continue
        gardes.append((calque, couleur, ms))
        objets[calque] = objets.get(calque, 0) + 1
    if not gardes:
        raise PlanNonGeoreference("Aucun objet du plan n’est dans le système détecté.")
    tous = np.vstack([p for _c, _k, ms in gardes for p, _f in ms])
    emprise = (tous[:, 0].min(), tous[:, 1].min(), tous[:, 0].max(), tous[:, 1].max())
    conv, methode = _convertisseur(systeme, emprise)
    lignes = [Ligne(calque, couleur, conv(p), f) for calque, couleur, ms in gardes for p, f in ms]
    return PlanDXF(chemin, systeme, lignes, objets, ecartes, methode)


# ---------------------------------------------------------------------------------------------------- calques
def _longueur(l: Ligne) -> float:
    p = l.points
    L = float(np.sum(np.hypot(*np.diff(p, axis=0).T))) if len(p) > 1 else 0.0
    if l.ferme and len(p) > 2:
        L += math.dist(p[-1], p[0])
    return L


def calques(plan: PlanDXF) -> list[Calque]:
    """Calques du plan, par ordre alphabétique : couleur (du premier objet), nombre d'objets, longueur dessinée."""
    res: dict[str, Calque] = {}
    for l in plan.lignes:
        c = res.setdefault(l.calque, Calque(l.calque, l.couleur, plan.objets.get(l.calque, 0), 0.0))
        c.longueur += _longueur(l)
    return sorted(res.values(), key=lambda c: c.nom.upper())


def _sans_accents(t: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn").upper()


def proposer_type(nom: str) -> Optional[str]:
    """Type de contrainte proposé d'après le nom du calque (bordure, franchissable, obstacle), ou None (fond)."""
    t = re.sub(r"[_\-.]", " ", _sans_accents(nom))
    if re.search(EXCLUS, t):
        return None
    if re.search(CANIVEAU, t) and re.search(BORDURE_NON_FRANCHISSABLE, t) and not re.search(FRANCHISSABLE_EXPLICITE, t):
        return "bordure"
    for code, motif in MOTIFS:
        if re.search(motif, t):
            return code
    return None


# ---------------------------------------------------------------------------------------------------- contraintes
def vers_contraintes(plan: PlanDXF, types: dict) -> list[dict]:
    """Contraintes (``gui.contraintes``) des calques choisis : {calque: « bordure » | « franchissable » |
    « obstacle »}. Les calques absents ou à None restent un simple fond."""
    import shapely
    from shapely import LineString, MultiLineString

    from .gui.contraintes import nouvelle
    res = []
    for calque in sorted(c for c, t in types.items() if t):
        type_ = types[calque]
        ouvertes = []
        for l in plan.lignes:
            if l.calque != calque:
                continue
            if l.ferme and len(l.points) >= 3:
                pts = shapely.simplify(LineString(np.vstack([l.points, l.points[:1]])), TOLERANCE_JONCTION)
                coords = list(pts.coords)[:-1]
                if len(coords) >= 3:
                    res.append(_marquer(nouvelle(type_, coords, ferme=True), calque))
            else:
                ouvertes.append(LineString(l.points))
        if not ouvertes:
            continue
        fusion = shapely.line_merge(MultiLineString(_recoller(ouvertes)))
        for g in getattr(fusion, "geoms", [fusion]):
            if g.is_empty or g.length < LONGUEUR_MIN:
                continue
            g = shapely.simplify(g, TOLERANCE_JONCTION / 2)
            coords = [(float(x), float(y)) for x, y in g.coords]
            if len(coords) >= 4 and math.dist(coords[0], coords[-1]) < 1e-6:    # segments refermés : contour
                res.append(_marquer(nouvelle(type_, coords[:-1], ferme=True), calque))
            elif len(coords) >= 2:
                res.append(_marquer(nouvelle(type_, coords), calque))
    return res


def _recoller(lignes: list) -> list:
    """Lignes dont les extrémités distantes de moins de ``TOLERANCE_JONCTION`` sont fusionnées en un même point
    (moyenne du groupe). Seules les extrémités bougent ; contrairement à un arrondi sur une grille, deux extrémités
    proches ne sont jamais séparées par une ligne de la grille."""
    from shapely import LineString
    coords = [np.asarray(l.coords, dtype=float) for l in lignes]
    bouts = np.array([c[k] for c in coords for k in (0, -1)])
    parent = list(range(len(bouts)))

    def racine(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    cases: dict = {}
    for i, (x, y) in enumerate(bouts):
        cx, cy = int(math.floor(x / TOLERANCE_JONCTION)), int(math.floor(y / TOLERANCE_JONCTION))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cases.get((cx + dx, cy + dy), ()):
                    if math.dist(bouts[i], bouts[j]) < TOLERANCE_JONCTION:
                        parent[racine(i)] = racine(j)
        cases.setdefault((cx, cy), []).append(i)
    groupes: dict = {}
    for i in range(len(bouts)):
        groupes.setdefault(racine(i), []).append(i)
    for membres in groupes.values():
        if len(membres) > 1:
            bouts[membres] = bouts[membres].mean(axis=0)
    res = []
    for k, c in enumerate(coords):
        c = c.copy()
        c[0], c[-1] = bouts[2 * k], bouts[2 * k + 1]
        if len(c) >= 2 and np.any(np.hypot(*np.diff(c, axis=0).T) > 0):
            res.append(LineString(c))
    return res


def _marquer(c: dict, calque: str) -> dict:
    c["source"] = SOURCE
    c["calque"] = calque
    return c


def sans_plan(contraintes: list) -> list:
    """Contraintes relevées sur la photo seulement (celles du plan sont recréées à chaque import)."""
    return [c for c in contraintes if c.get("source") != SOURCE]
