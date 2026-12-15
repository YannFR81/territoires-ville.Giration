"""Serveur MCP de Giration : socle commun (copie conforme), outils appelés en direct, puis à travers le SDK mcp."""
import asyncio
import hashlib
import math
from pathlib import Path

import ezdxf
import pytest

from giration.exports.reprojection import changement
from giration.serveur_mcp import outils
from giration.serveur_mcp.socle import VERSION_SOCLE, ErreurOutil, json_propre

# Empreinte SHA-256 de socle.py (fins de ligne LF) pour chaque version du socle commun. Le même dictionnaire est
# recopié dans les tests de chaque logiciel (StructUrb, Girabase…) : une copie retouchée ou en retard échoue ici.
EMPREINTES_SOCLE = {
    "1.0.0": "b1c3fee99179b892b51150f9250e9ac387dc64e21c7a2429f3954f153f057bb0",
}
SEMI = "articule-tracteur-4x2-semi-standard-1360"
X0, Y0 = 1_619_790.0, 3_142_730.0          # Garrevaques, CC44


def test_socle_copie_conforme():
    texte = (Path(outils.__file__).with_name("socle.py")).read_bytes().replace(b"\r\n", b"\n")
    assert VERSION_SOCLE in EMPREINTES_SOCLE, "nouvelle version du socle : ajoutez son empreinte"
    assert hashlib.sha256(texte).hexdigest() == EMPREINTES_SOCLE[VERSION_SOCLE], \
        "socle.py diffère de la référence : ne le modifiez que dans Giration, puis recopiez-le"


def test_json_propre():
    import numpy as np
    assert json_propre({"a": np.float64(1.5), "b": math.inf, "c": (np.int32(2), Path("x"))}) == \
        {"a": 1.5, "b": None, "c": [2, "x"]}


def test_vehicules_et_fiche():
    tous = outils.vehicules()
    assert tous["nombre"] > 20 and any(v["id"] == SEMI for v in tous["vehicules"])
    assert 0 < outils.vehicules("semi")["nombre"] < tous["nombre"]
    f = outils.fiche_vehicule(SEMI)
    assert f["remorques"] == 1 and 4.5 < f["rayon_trace_min_m"] < 12
    with pytest.raises(KeyError, match="Aucun véhicule"):
        outils.fiche_vehicule("tracteur lunaire")


def test_calculer_trace():
    r = outils.calculer_trace(SEMI, [[30, 0], ["angle", -12, -90], [30, 0]])
    assert r["verdict"] in ("POSSIBLE", "POSSIBLE AVEC RÉSERVES") and r["mesures"]["longueur_trace"] == \
        pytest.approx(60 + 12 * math.pi / 2, abs=0.1)
    assert "Résultat" in r["rapport"]
    r = outils.calculer_trace(SEMI, [[20, 0], ["angle", -4, -90], [20, 0]])   # sous le rayon minimal (5,9 m)
    assert r["verdict"] == "IMPOSSIBLE"
    # forme « angle » : le sens vient de la déviation (essai réel : ["angle", -15, 90] tournait à gauche)
    droite = outils.calculer_trace(SEMI, [[20, 0], ["angle", 15, -90], [20, 0]])["mesures"]
    assert droite["largeur_carrosserie_droite"] > droite["largeur_carrosserie_gauche"]
    assert outils.calculer_trace(SEMI, [[20, 0], ["angle", -15, -90], [20, 0]])["mesures"] == droite
    with pytest.raises(ErreurOutil, match="contradictoire"):
        outils.calculer_trace(SEMI, [[20, 0], ["angle", -15, 90]])
    with pytest.raises(ErreurOutil, match="Morceau illisible"):
        outils.calculer_trace(SEMI, [[1, 2, 3]])
    with pytest.raises(ErreurOutil, match="Conduite inconnue"):
        outils.calculer_trace(SEMI, [[20, 0]], conduite="sportive")


def _virage_l93():
    """Trajet L93 : 30 m vers l'Est, virage à droite R 12 m de 90°, 30 m vers le Sud (polyligne avec renflement)."""
    x0, y0 = changement("L93", source="CC44").point(X0, Y0)
    pts = [(x0, y0), (x0 + 30, y0), (x0 + 42, y0 - 12), (x0 + 42, y0 - 42)]
    return (x0, y0), pts, [0.0, -math.tan(math.pi / 8), 0.0, 0.0]


def test_calculer_dxf_et_ecrasement(tmp_path):
    _, pts, bul = _virage_l93()
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    doc.modelspace().add_lwpolyline([(x, y, 0, 0, b) for (x, y), b in zip(pts, bul)], format="xyseb",
                                     dxfattribs={"layer": "GIR_AXE"})
    doc.saveas(tmp_path / "virage.dxf")
    sortie = tmp_path / "sortie"
    r = outils.calculer_dxf(str(tmp_path / "virage.dxf"), [SEMI], dossier_sortie=str(sortie), formats=["json", "txt"])
    assert len(r["resultats"]) == 1 and len(r["fichiers"]) == 2 and all(Path(f).exists() for f in r["fichiers"])
    with pytest.raises(ErreurOutil, match="ecraser=True"):
        outils.calculer_dxf(str(tmp_path / "virage.dxf"), [SEMI], dossier_sortie=str(sortie), formats=["json", "txt"])
    r = outils.calculer_dxf(str(tmp_path / "virage.dxf"), [SEMI], dossier_sortie=str(sortie), formats=["json"],
                            ecraser=True)
    assert r["fichiers"]
    with pytest.raises(ErreurOutil, match="n’existe pas"):
        outils.calculer_dxf(str(tmp_path / "absent.dxf"), [SEMI])
    with pytest.raises(ErreurOutil, match="chemin absolu"):
        outils.calculer_dxf("virage.dxf", [SEMI])


def _plan_projet(chemin, avec_bordure=True):
    """Plan CC44 : trajet en virage sur GIR_AXE, bordure du coin intérieur à 2,5 m à l'intérieur (la remorque coupe
    le virage), mur loin au nord, marquage (fond)."""
    ch = changement("CC44", source="L93")
    (x0, y0), pts, bul = _virage_l93()
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_lwpolyline([(*ch.point(x, y), 0, 0, b) for (x, y), b in zip(pts, bul)], format="xyseb",
                       dxfattribs={"layer": "GIR_AXE"})
    cx, cy = x0 + 30, y0 - 12
    if avec_bordure:
        arc = [(cx + 9.5 * math.cos(a), cy + 9.5 * math.sin(a)) for a in [math.pi / 2 - k * math.pi / 48 for k in range(25)]]
        msp.add_lwpolyline([ch.point(*p) for p in arc], dxfattribs={"layer": "BORDURE_T2"})
    msp.add_line(ch.point(x0 - 10, y0 + 40), ch.point(x0 + 60, y0 + 40), dxfattribs={"layer": "MUR"})
    msp.add_line(ch.point(x0, y0 + 3), ch.point(x0 + 20, y0 + 3), dxfattribs={"layer": "MARQUAGE_AXE"})
    doc.saveas(chemin)
    return chemin


def test_lire_plan_dxf(tmp_path):
    r = outils.lire_plan_dxf(str(_plan_projet(tmp_path / "projet.dxf")))
    assert r["systeme"] == "CC44" and r["objets_ecartes"] == 0
    c = {k["nom"]: k["controle_propose"] for k in r["calques"]}
    assert c == {"BORDURE_T2": "bordure", "GIR_AXE": None, "MARQUAGE_AXE": None, "MUR": "obstacle"}


def test_controler_trajet_sur_plan(tmp_path):
    r = outils.controler_trajet_sur_plan(str(_plan_projet(tmp_path / "projet.dxf")), SEMI)
    assert r["calques_controles"] == {"BORDURE_T2": "bordure", "MUR": "obstacle"}
    t = r["trajets"][0]
    assert t["verdict"] == "IMPOSSIBLE"
    assert t["conflits"][0]["calque"] == "BORDURE_T2" and t["conflits"][0]["grave"] \
        and t["conflits"][0]["depassement_m"] > 0.5
    # la bordure passée en fond : plus de conflit
    r = outils.controler_trajet_sur_plan(str(tmp_path / "projet.dxf"), SEMI, controles={"BORDURE_T2": "fond"})
    assert r["calques_controles"] == {} and r["trajets"][0]["conflits"] == []
    with pytest.raises(ErreurOutil, match="Aucun trajet"):
        outils.controler_trajet_sur_plan(str(tmp_path / "projet.dxf"), SEMI, calque_trajet="TRAJET")
    with pytest.raises(ErreurOutil, match="absent"):
        outils.controler_trajet_sur_plan(str(tmp_path / "projet.dxf"), SEMI, controles={"ILOT": "bordure"})


# ---------------------------------------------------------------------------------------------------- à travers MCP
def test_serveur_mcp():
    pytest.importorskip("mcp.server.mcpserver")
    from mcp.server.mcpserver.exceptions import ToolError

    from giration.serveur_mcp.serveur import serveur

    s = serveur()

    async def scenario():
        noms = {t.name for t in await s.list_tools()}
        assert noms == {"a_propos", "vehicules", "fiche_vehicule", "calculer_trace", "calculer_dxf", "lire_plan_dxf",
                        "controler_trajet_sur_plan", "valider_moteur",
                        "fenetre_etat", "fenetre_importer_plan_dxf", "fenetre_calques_plan_dxf",
                        "fenetre_retirer_plan_dxf", "fenetre_vehicule", "fenetre_tracer", "fenetre_nouvelle_variante",
                        "fenetre_choisir_variante", "fenetre_annuler", "fenetre_retablir", "fenetre_centrer",
                        "fenetre_capture"}
        r = await s.call_tool("a_propos", {})
        texte = str(r)
        assert "Giration" in texte and VERSION_SOCLE in texte and "YannFR81" in texte
        with pytest.raises(ToolError, match="Aucun véhicule ne correspond"):
            await s.call_tool("fiche_vehicule", {"vehicule": "tracteur lunaire"})
        r = await s.call_tool("calculer_trace", {"vehicule": SEMI, "morceaux": [[30, 0], ["angle", -12, -90]]})
        assert "POSSIBLE" in str(r)
    asyncio.run(scenario())
