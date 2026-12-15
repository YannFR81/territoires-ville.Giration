"""Pilotage direct de la fenêtre par une IA (demande de YannFR81, sur le modèle d'IngeTrazo) — partie Qt.

``PontIA`` écoute sur 127.0.0.1 (fil à part) et confie chaque requête au fil principal de Qt ; ``Pilote`` y agit sur
la fenêtre comme l'utilisateur : chaque modification est une étape de l'historique « IA : … », annulable (Ctrl+Z).
Aucun outil n'ouvre de fenêtre de dialogue ; si l'utilisateur en a une ouverte, la requête est refusée.
Protocole et annonce : ``giration/pont.py``.
"""
from __future__ import annotations

import hmac
import json
import math
import re
import secrets
import socket
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

from .. import __version__
from ..pont import ecrire_annonce, effacer_annonce

DELAI_FIL_PRINCIPAL = 85.0
TYPES = ("bordure", "obstacle", "franchissable")
VERDICTS = {"Passe": "POSSIBLE", "Passe avec réserves": "POSSIBLE AVEC RÉSERVES",
            "Impossible en l'état": "IMPOSSIBLE", "Calcul impossible": "IMPOSSIBLE"}


def _texte(html: str) -> str:
    t = re.sub(r"<br\s*/?>", " ", html or "")
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", " ", t).replace("&nbsp;", " ").strip()


def _nombre(v) -> Optional[float]:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


class Pilote:
    """Outils exécutés dans le fil principal ; chacun rend l'état de la fenêtre (ou un petit dictionnaire)."""
    OUTILS = ("etat", "importer_plan_dxf", "calques_plan_dxf", "retirer_plan_dxf", "vehicule", "tracer",
              "nouvelle_variante", "choisir_variante", "annuler", "retablir", "centrer", "capture")

    def __init__(self, fenetre):
        self.f = fenetre

    # ------------------------------------------------------------------ outils
    @contextmanager
    def _action(self):
        """Les modifications faites ici sont signées « IA : » dans l'historique ; la saisie en cours est terminée."""
        f = self.f
        if f.carte.mode != "modifier":
            f.choisir_mode("modifier")
        avant = (len(f.historique.libelles()), f.historique.index)
        f._par_ia = True
        try:
            yield
        finally:
            f._par_ia = False
        if (len(f.historique.libelles()), f.historique.index) != avant:      # rien de changé : rien à annoncer
            f.statusBar().showMessage(f"Action de l’IA : {self._derniere()}", 8000)

    def _derniere(self) -> str:
        """Libellé de l'étape courante (les étapes annulées, gardées pour Ctrl+Y, sont au-dessus)."""
        h = self.f.historique
        return h.libelles()[h.index]

    def etat(self) -> dict:
        f = self.f
        p, var = f.projet, f.variante
        veh = f.vehicule
        pd = p.plan_dxf
        plan = None
        if pd is not None:
            plan = {"fichier": pd.get("chemin"), "systeme": pd.get("systeme"), "charge": f.plan is not None,
                    "ignorer_chaussee": p.ignorer_chaussee, "calques": []}
            if f.plan is not None:
                from ..plan_dxf import calques
                types, masques = pd.get("types") or {}, set(pd.get("masques") or [])
                plan["calques"] = [{"nom": c.nom, "objets": c.objets, "controle": types.get(c.nom),
                                    "affiche": c.nom not in masques} for c in calques(f.plan)]
        en_cours = f._occupe or f._gen_affiche < f._gen
        titre = re.search(r"<b>(.*?)</b>", f.verdict.text() or "")
        titre = titre.group(1) if titre else ""
        res = f.resultat
        resultat = None
        if res is not None:
            resultat = {"mesures": {k: _nombre(v) for k, v in res.mesures().items()},
                        "alertes": [a.message for a in res.alertes if a.niveau != "info"],
                        "rapport": res.rapport()}
        return {
            "projet": f.chemin.stem if f.chemin else "Nouveau projet", "fichier": str(f.chemin) if f.chemin else None,
            "systeme": p.systeme, "modifie": f.modifie,
            "plan_dxf": plan,
            "variantes": [{"nom": v.nom, "vehicule": v.vehicule_id, "points": len(v.points),
                           "active": i == p.active} for i, v in enumerate(p.variantes)],
            "vehicule": {"id": veh.id, "nom": veh.nom, "rayon_trace_min_m": veh.rayon_P_min()},
            "routes_bd_topo": {"troncons": len(f.chaussee.axes), "ignorees": bool(p.ignorer_chaussee)},
            "conduite": var.conduite,
            "trace": {"systeme": p.systeme, "points": [list(map(float, q)) for q in var.points],
                      "rayons": list(var.rayons)},
            "calcul_en_cours": bool(en_cours),
            "verdict": VERDICTS.get(titre) if not en_cours else None,
            "verdict_fenetre": _texte(f.verdict.text()),
            "conflits": [c.message() for c in (f.conflits or [])],
            "resultat": resultat,
            "historique": self._derniere(),
            "peut_retablir": f.historique.peut_retablir,
        }

    def importer_plan_dxf(self, chemin: str, systeme: str = "", controles: Optional[dict] = None,
                          masques: Optional[list] = None, ignorer_chaussee: bool = True) -> dict:
        from ..plan_dxf import PlanNonGeoreference, calques, lire_plan, proposer_type
        f = self.f
        if f.projet.systeme is None and any(v.points for v in f.projet.variantes):
            raise ValueError("Ce projet est dans un plan local (hors métropole) : le plan DXF ne peut pas y être calé. "
                             "Commencez un nouveau projet dans Giration.")
        try:
            plan = lire_plan(chemin, systeme or None)
        except PlanNonGeoreference as exc:
            raise ValueError(f"{exc} Si le plan est bien géoréférencé, indiquez son système (systeme=« CC44 », "
                             "« L93 »…).") from exc
        noms = [c.nom for c in calques(plan)]
        types = {n: t for n in noms if (t := proposer_type(n))}
        types.update(self._controles(controles, noms))
        types = {c: t for c, t in types.items() if t}
        with self._action():
            f.appliquer_plan(plan, types, self._calques(masques or [], noms), bool(ignorer_chaussee))
        return self.etat()

    def calques_plan_dxf(self, masquer: Optional[list] = None, afficher: Optional[list] = None,
                         controles: Optional[dict] = None) -> dict:
        from ..plan_dxf import calques
        f = self.f
        if f.plan is None or f.projet.plan_dxf is None:
            raise ValueError("Aucun plan DXF dans Giration : importez-le d’abord (fenetre_importer_plan_dxf).")
        pd = f.projet.plan_dxf
        noms = [c.nom for c in calques(f.plan)]
        masques = set(pd.get("masques") or []) | set(self._calques(masquer or [], noms))
        masques -= set(self._calques(afficher or [], noms))
        types = dict(pd.get("types") or {})
        types.update(self._controles(controles, noms))
        types = {c: t for c, t in types.items() if t}
        with self._action():
            f.appliquer_plan(f.plan, types, sorted(masques), f.projet.ignorer_chaussee, centrer=False)
        return self.etat()

    def retirer_plan_dxf(self) -> dict:
        if self.f.projet.plan_dxf is None:
            raise ValueError("Aucun plan DXF dans Giration.")
        with self._action():
            self.f.retirer_plan_dxf()
        return self.etat()

    def vehicule(self, vehicule: str) -> dict:
        f = self.f
        if not vehicule or not str(vehicule).strip():
            raise ValueError("Indiquez un véhicule (identifiant ou mot-clé : voir l’outil vehicules).")
        try:
            v = f.biblio.get(str(vehicule).strip())
        except KeyError as exc:
            raise ValueError(exc.args[0] if exc.args else str(exc)) from exc
        if v.id != f.variante.vehicule_id:
            with self._action():
                f.variante.vehicule_id = v.id
                f.reglages.setValue("vehicule", v.id)
                f._changer(f"Véhicule : {v.nom.split(' — ')[0]}")
        return self.etat()

    def tracer(self, points: list, rayons: Optional[list] = None, systeme: str = "", conduite: str = "") -> dict:
        from ..exports.reprojection import changement
        from ..georef import Georef
        f = self.f
        try:
            pts = [[float(q[0]), float(q[1])] for q in points or []]
        except (TypeError, ValueError, IndexError) as exc:
            raise ValueError("points : liste de [x, y] en mètres.") from exc
        if len(pts) < 2:
            raise ValueError("Le tracé demande au moins 2 points : départ, sommets, arrivée (milieu de l’essieu avant).")
        if rayons is not None and len(rayons) != len(pts):
            raise ValueError(f"rayons : un par point ({len(pts)}), None pour le rayon automatique.")
        ray = [(None if r is None or float(r) <= 0 else float(r)) for r in (rayons or [None] * len(pts))]
        ray[0] = ray[-1] = None
        sys_ = (systeme or "L93").strip().upper()
        if sys_ in ("", "LOCAL"):
            sys_ = None
        autres = any(v.points for i, v in enumerate(f.projet.variantes) if i != f.projet.active)
        if sys_ is not None:
            if f.projet.systeme is None and (autres or f.projet.plan_dxf):
                raise ValueError("Ce projet est en repère local : donnez les points sans système (systeme=« local »).")
            if f.projet.systeme != "L93":                  # projet encore vide (hors métropole) : passe en Lambert-93
                f.geo, f.repere = Georef("L93"), None
                f.projet.systeme, f.projet.origine = "L93", None
            if sys_ != "L93":
                try:
                    ch = changement("L93", source=sys_)
                except (KeyError, ValueError) as exc:
                    raise ValueError(f"Système inconnu : « {systeme} » (L93, CC42 à CC50).") from exc
                pts = [list(map(float, ch.point(x, y))) for x, y in pts]
        elif f.projet.systeme is not None:
            raise ValueError("Le projet est en Lambert-93 : indiquez le système des points (L93 ou CC44…).")
        if conduite:
            from ..serveur_mcp.outils import CONDUITES
            c = CONDUITES.get(conduite.strip().lower())
            if c is None:
                raise ValueError(f"Conduite inconnue : « {conduite} » (prudent, normal ou expérimenté).")
            f.variante.conduite = c
        with self._action():
            var = f.variante
            var.points, var.rayons, var.au_mieux = pts, ray, False
            f.selection = None
            f.avant_correction = f.proposition = None
            f._changer(f"Tracé de {len(pts)} points")
            if f.plan is None:
                f.centrer_giration()
        return self.etat()

    def nouvelle_variante(self, nom: str = "") -> dict:
        f = self.f
        if nom and any(v.nom == nom for v in f.projet.variantes):
            raise ValueError(f"La variante « {nom} » existe déjà.")
        with self._action():
            f.nouvelle_variante()
            if nom:
                f.projet.variante.nom = nom
                f._changer(f"Variante renommée {nom}", calcul=False)
        return self.etat()

    def choisir_variante(self, nom: str) -> dict:
        f = self.f
        noms = [v.nom for v in f.projet.variantes]
        if nom not in noms:
            raise ValueError(f"Variante inconnue : « {nom} » ({', '.join(noms)}).")
        if noms.index(nom) != f.projet.active:
            with self._action():
                f.projet.active = noms.index(nom)
                f.selection = None
                f._changer(f"Variante {nom} activée")             # comme un clic dans la liste des variantes
        return self.etat()

    def annuler(self) -> dict:
        self.f.annuler()
        return self.etat()

    def retablir(self) -> dict:
        self.f.retablir()
        return self.etat()

    def centrer(self) -> dict:
        f = self.f
        if any(v.points for v in f.projet.variantes):
            f.centrer_giration()
        elif f.plan is not None:
            f.centrer_plan()
        return self.etat()

    def capture(self, chemin: str) -> dict:
        p = Path(chemin)
        if not p.is_absolute() or p.suffix.lower() != ".png":
            raise ValueError("capture : chemin absolu d’un fichier .png.")
        p.parent.mkdir(parents=True, exist_ok=True)
        if not self.f.grab().save(str(p), "PNG"):
            raise ValueError(f"Impossible d’écrire {p}.")
        return {"image": str(p), "largeur": self.f.width(), "hauteur": self.f.height()}

    # ------------------------------------------------------------------ contrôles des arguments
    @staticmethod
    def _calques(liste, noms: list) -> list:
        inconnus = [c for c in liste if c not in noms]
        if inconnus:
            raise ValueError(f"Calque(s) absent(s) du plan : {', '.join(map(str, inconnus))}.")
        return list(liste)

    @staticmethod
    def _controles(controles: Optional[dict], noms: list) -> dict:
        if not controles:
            return {}
        Pilote._calques(list(controles), noms)
        mauvais = {c: t for c, t in controles.items() if t not in TYPES + ("fond", None)}
        if mauvais:
            raise ValueError(f"Contrôle inconnu : {mauvais} (bordure, obstacle, franchissable ou fond).")
        return {c: (None if t in ("fond", None) else t) for c, t in controles.items()}


class PontIA(QObject):
    """Écoute locale de la fenêtre ; une requête à la fois, exécutée dans le fil principal."""
    _relais = Signal(object)

    def __init__(self, fenetre):
        super().__init__(fenetre)
        self.pilote = Pilote(fenetre)
        self.jeton = secrets.token_hex(24)
        self.port: Optional[int] = None
        self._srv: Optional[socket.socket] = None
        self._arret = threading.Event()
        self._annonce: Optional[Path] = None
        self._relais.connect(self._executer, Qt.QueuedConnection)

    @property
    def actif(self) -> bool:
        return self._srv is not None

    def demarrer(self) -> int:
        if self._srv is not None:
            return self.port
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        srv.settimeout(0.3)
        self._srv, self.port = srv, srv.getsockname()[1]
        self._arret = threading.Event()
        self._annonce = ecrire_annonce(self.port, self.jeton, __version__)
        threading.Thread(target=self._servir, args=(srv, self._arret), name="pont-ia", daemon=True).start()
        return self.port

    def arreter(self) -> None:
        self._arret.set()
        effacer_annonce(self._annonce)
        self._annonce = None
        if self._srv is not None:
            try:
                self._srv.close()
            except OSError:
                pass
        self._srv, self.port = None, None

    # ------------------------------------------------------------------ fil d'écoute
    def _servir(self, srv: socket.socket, arret: threading.Event) -> None:
        while not arret.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with conn:
                conn.settimeout(0.3)
                tampon = b""
                while not arret.is_set():
                    try:
                        morceau = conn.recv(65536)
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    if not morceau:
                        break
                    tampon += morceau
                    if len(tampon) > 4_000_000:
                        break
                    if b"\n" not in tampon:
                        continue
                    *lignes, tampon = tampon.split(b"\n")
                    fermer = False
                    for ligne in lignes:
                        if not ligne.strip():
                            continue
                        reponse = self._repondre(ligne, arret)
                        if reponse is None:                # pas une requête (ex. page web en HTTP) : on coupe
                            fermer = True
                            break
                        try:
                            conn.sendall(reponse)
                        except OSError:
                            fermer = True
                            break
                    if fermer:
                        break

    def _repondre(self, ligne: bytes, arret: threading.Event) -> Optional[bytes]:
        try:
            req = json.loads(ligne)
        except ValueError:
            return None
        if not isinstance(req, dict):
            return None
        if not hmac.compare_digest(str(req.get("jeton", "")), self.jeton):
            rep = {"ok": False, "erreur": "jeton refusé : relancez le connecteur MCP de Giration."}
        else:
            job = {"req": req, "fait": threading.Event(), "rep": None}
            self._relais.emit(job)
            if not job["fait"].wait(DELAI_FIL_PRINCIPAL) or arret.is_set():
                job["fait"].set()                      # une requête expirée ne doit jamais s'exécuter plus tard
            rep = job["rep"] or {"ok": False, "erreur": "Giration n’a pas répondu à temps (fenêtre de dialogue "
                                                        "ouverte ?)."}
        return (json.dumps(rep, ensure_ascii=False, default=str) + "\n").encode("utf-8")

    # ------------------------------------------------------------------ fil principal
    @Slot(object)
    def _executer(self, job: dict) -> None:
        if job["fait"].is_set():
            return
        req = job["req"]
        outil = str(req.get("outil", ""))
        try:
            if outil not in Pilote.OUTILS:
                raise ValueError(f"Outil inconnu de la fenêtre : « {outil} ».")
            modale = QApplication.activeModalWidget()
            if modale is not None:
                raise ValueError(f"Une fenêtre de dialogue est ouverte dans Giration (« {modale.windowTitle()} ») : "
                                 "fermez-la, puis réessayez.")
            args = req.get("args") or {}
            if not isinstance(args, dict):
                raise ValueError("args : dictionnaire attendu.")
            job["rep"] = {"ok": True, "resultat": getattr(self.pilote, outil)(**args)}
        except TypeError as exc:
            job["rep"] = {"ok": False, "erreur": f"Arguments invalides pour « {outil} » : {exc}"}
        except (ValueError, KeyError, OSError) as exc:
            job["rep"] = {"ok": False, "erreur": str(exc.args[0] if exc.args else exc)}
        except Exception as exc:                       # noqa: BLE001 — rendu à l'IA, la fenêtre continue
            job["rep"] = {"ok": False, "erreur": f"Erreur interne de Giration ({type(exc).__name__} : {exc})."}
        finally:
            job["fait"].set()
