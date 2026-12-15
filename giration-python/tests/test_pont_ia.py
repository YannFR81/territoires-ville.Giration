"""Pilotage direct de la fenêtre par une IA (demande de YannFR81, comme IngeTrazo) : Giration ouvert écoute en local,
le serveur MCP (outils ``fenetre_*``) agit dans la fenêtre ; chaque action est une étape annulable « IA : … »."""
import json
import os
import socket
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ezdxf = pytest.importorskip("ezdxf")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from giration import pont  # noqa: E402
from giration.serveur_mcp import fenetre as outils_fenetre  # noqa: E402
from giration.serveur_mcp.socle import ErreurOutil  # noqa: E402

X0, Y0 = 1_619_790.0, 3_142_730.0          # Garrevaques, CC44 (comme test_fenetre_plan)


def _plan(chemin):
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
def fenetre(tmp_path, monkeypatch):
    monkeypatch.setenv("GIRATION_PONT_DOSSIER", str(tmp_path / "pont"))
    app = QApplication.instance() or QApplication([])
    app.setOrganizationName("Giration Tests")
    app.setApplicationName("Giration")
    from PySide6.QtCore import QSettings
    from giration.gui.fenetre import FenetreGiration
    avant = {k: QSettings().value(k) for k in QSettings().allKeys()}
    f = FenetreGiration()
    f.client.obtenir_json = lambda url, rappel, essai=1: rappel(None, "hors ligne")
    yield f
    f.modifie = False
    f.close()
    r = QSettings()
    r.clear()
    for k, v in avant.items():
        r.setValue(k, v)


def _ia(fonction, *args, **kwargs):
    """Appel du côté de l'IA (autre fil) pendant que la fenêtre tourne (boucle d'événements de ce fil)."""
    sortie = {}

    def fil():
        try:
            sortie["r"] = fonction(*args, **kwargs)
        except Exception as exc:                       # noqa: BLE001 — rendu au test
            sortie["e"] = exc
    t = threading.Thread(target=fil)
    t.start()
    fin = time.time() + 60
    while t.is_alive() and time.time() < fin:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    t.join(1)
    if "e" in sortie:
        raise sortie["e"]
    return sortie["r"]


def test_annonce_et_etat(fenetre):
    """La fenêtre s'annonce (port + jeton) dans le dossier du pont ; l'IA lit l'état du projet."""
    annonces = pont.annonces()
    assert len(annonces) == 1 and annonces[0]["port"] == fenetre.pont_ia.port
    e = _ia(outils_fenetre.fenetre_etat)
    assert e["plan_dxf"] is None and e["variantes"][0]["active"] and e["trace"]["points"] == []
    assert e["calcul_en_cours"] is False and e["verdict"] is None


def test_plan_vehicule_trace_annulation(fenetre, tmp_path):
    """L'IA importe le plan (contrôles proposés), masque un calque, choisit le véhicule, trace à travers la bordure :
    la fenêtre montre le conflit ; tout est dans l'historique « IA : … » et s'annule."""
    f = fenetre
    dxf = _plan(str(tmp_path / "carrefour.dxf"))
    e = _ia(outils_fenetre.fenetre_importer_plan_dxf, dxf)
    assert e["plan_dxf"]["systeme"] == "CC44" and f.plan is not None
    cal = {c["nom"]: c for c in e["plan_dxf"]["calques"]}
    assert cal["BORDURE_I1"]["controle"] == "bordure" and cal["AXE"]["controle"] is None
    assert f.historique.libelles()[-1].startswith("IA : Plan DXF")

    e = _ia(outils_fenetre.fenetre_calques_plan_dxf, masquer=["AXE"], controles={"MUR": "fond"})
    cal = {c["nom"]: c for c in e["plan_dxf"]["calques"]}
    assert cal["AXE"]["affiche"] is False and cal["MUR"]["controle"] is None
    assert f.projet.plan_dxf["masques"] == ["AXE"] and "MUR" not in f.projet.plan_dxf["types"]

    e = _ia(outils_fenetre.fenetre_vehicule, "certu-camion-semi-remorque")
    assert e["vehicule"]["id"] == "certu-camion-semi-remorque" == f.variante.vehicule_id

    e = _ia(outils_fenetre.fenetre_tracer, [[X0 - 25, Y0], [X0 + 75, Y0]], systeme="CC44")
    assert e["calcul_en_cours"] is False and len(f.variante.points) == 2
    assert e["verdict"] == "IMPOSSIBLE"                               # le trajet traverse la bordure
    assert any("bordure" in c for c in e["conflits"])
    x, y = f.variante.points[0]                                       # rangé en Lambert-93, comme le plan
    assert abs(x - X0) > 1000 or abs(y - Y0) > 1000
    assert f.historique.libelles()[-1] == "IA : Tracé de 2 points"

    e = _ia(outils_fenetre.fenetre_annuler)
    assert f.variante.points == [] and e["trace"]["points"] == []
    assert e["historique"] == "IA : Véhicule : Camion semi-remorque (CERTU)" and e["peut_retablir"]  # retour d'Antigravity
    e = _ia(outils_fenetre.fenetre_retablir)
    assert e["historique"] == "IA : Tracé de 2 points" and not e["peut_retablir"]


def test_capture_et_variantes(fenetre, tmp_path):
    f = fenetre
    e = _ia(outils_fenetre.fenetre_nouvelle_variante, "Bus")
    assert [v["nom"] for v in e["variantes"]] == ["A", "Bus"] and f.projet.variante.nom == "Bus"
    e = _ia(outils_fenetre.fenetre_choisir_variante, "A")
    assert f.projet.active == 0
    with pytest.raises(ErreurOutil, match="Variante inconnue"):
        _ia(outils_fenetre.fenetre_choisir_variante, "Z")
    png = tmp_path / "vue.png"
    r = _ia(outils_fenetre.fenetre_capture, str(png))
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and r["image"] == str(png)
    with pytest.raises(ErreurOutil, match="déjà présent"):
        _ia(outils_fenetre.fenetre_capture, str(png))


def test_erreurs_claires(fenetre, tmp_path):
    with pytest.raises(ErreurOutil, match="ambigu|plusieurs"):
        _ia(outils_fenetre.fenetre_vehicule, "semi-remorque")
    with pytest.raises(ErreurOutil, match="au moins 2 points"):
        _ia(outils_fenetre.fenetre_tracer, [[0, 0]])
    with pytest.raises(ErreurOutil, match="Aucun plan DXF"):
        _ia(outils_fenetre.fenetre_calques_plan_dxf, masquer=["AXE"])


def test_securite_du_pont(fenetre):
    """Seul un client qui connaît le jeton (fichier d'annonce local) est écouté ; une requête HTTP (page web qui
    viserait le port) ferme la connexion sans rien exécuter."""
    port = fenetre.pont_ia.port
    nb = len(fenetre.historique.libelles())

    def envoyer(octets):
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(octets)
            s.settimeout(5)
            try:
                return s.recv(4096)
            except (socket.timeout, ConnectionError):
                return b""
    r = json.loads(_ia(envoyer, json.dumps({"jeton": "faux", "outil": "annuler", "args": {}}).encode() + b"\n"))
    assert r["ok"] is False and "jeton" in r["erreur"]
    assert _ia(envoyer, b'POST / HTTP/1.1\r\nHost: x\r\n\r\n{"outil":"nouvelle_variante"}\n') == b""
    assert len(fenetre.historique.libelles()) == nb


def test_sans_fenetre(tmp_path, monkeypatch):
    monkeypatch.setenv("GIRATION_PONT_DOSSIER", str(tmp_path / "vide"))
    with pytest.raises(ErreurOutil, match="Ouvrez Giration"):
        outils_fenetre.fenetre_etat()
    d = tmp_path / "vide"                                             # annonce d'une fenêtre fermée : ignorée
    d.mkdir()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        libre = s.getsockname()[1]
    (d / "1-1.json").write_text(json.dumps({"port": libre, "jeton": "x", "debut": 1}), encoding="utf-8")
    with pytest.raises(ErreurOutil, match="Ouvrez Giration"):
        outils_fenetre.fenetre_etat()
    assert not (d / "1-1.json").exists()


def test_outils_declares():
    from giration.serveur_mcp.outils import OUTILS
    noms = {f.__name__ for f in OUTILS}
    assert {"fenetre_etat", "fenetre_importer_plan_dxf", "fenetre_tracer", "fenetre_capture"} <= noms


def test_routes_ignorees_signalees(fenetre):
    """Recharger les routes avec la chaussée BD TOPO ignorée (carrefour en projet) : le chargement est annoncé avec la
    raison pour laquelle rien ne s'affiche ; fenetre_etat dit combien de tronçons sont chargés (retour de YannFR81)."""
    from pathlib import Path
    donnees = json.loads((Path(__file__).resolve().parents[1] / "giration" / "carto" / "donnees"
                          / "bdtopo_lombers_d71_d41.json").read_text(encoding="utf-8"))
    f = fenetre
    f.client.obtenir_json = lambda url, rappel, essai=1: (rappel(donnees, None) if "troncon" in url
                                                          else rappel({"type": "FeatureCollection", "features": []}, None))
    f.projet.ignorer_chaussee = True
    f.charger_routes(forcer=True, centre=(43.816125913246864, 2.1697864490453114))
    assert "Chaussée ignorée" in f.statusBar().currentMessage()
    e = _ia(outils_fenetre.fenetre_etat)
    assert e["routes_bd_topo"]["troncons"] > 0 and e["routes_bd_topo"]["ignorees"] is True
