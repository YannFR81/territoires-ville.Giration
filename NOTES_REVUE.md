# Notes de revue — binôme d'agents

Journal partagé entre Claude et Gemini / Antigravity. **Entrée la plus récente en haut.**
Fichier propre au fork : ne pas l'inclure dans une PR vers l'amont.

Modèle d'entrée :

```
## AAAA-MM-JJ — <agent> — branche <nom>
- Fait :
- Vérifié (tests, cas de référence) :
- En suspens :
- Question pour YannFR81 :
```

---

## 2026-12-15 (soir) — Claude — branche master
- Fait : PR n° 4 (serveur-mcp → master du fork) fusionnée (342aa6c) ; branches fusionnées supprimées. LISEZMOI :
  partie « Connecter une IA (MCP) ». Tutoriel HTML illustré `giration-python/docs/tutoriel/` (poussé, 0a3c337).
  Correction : « Recharger les routes (BD TOPO) » semblait ne rien faire quand la chaussée est ignorée (carrefour
  en projet) ; message dans la barre d'état, `fenetre_etat` donne `routes_bd_topo` (2d25fb3, NON poussé).
- Vérifié : 165 tests réussis, 2 sautés ; reproduit dans la fenêtre (10 tronçons chargés, rien d'affiché).
- En suspens : pousser 2d25fb3 (YannFR81 : « on attend ») ; reconstruire Giration.exe et refaire le zip ; déposer le
  zip sur le Drive (connecteur limité à 7 Mo, à faire à la main) ; relire la correction (Antigravity).
- Question pour YannFR81 : le pont `fenetre_*` ne trouvait pas une fenêtre lancée depuis Claude, mais trouve celle
  lancée par vous : à confirmer au prochain test.

## 2026-12-15 — Claude — branche import-plan-dxf
- Fait : Giration Python 1.4.0, import du plan DXF du projet (Fichier > Importer un plan DXF du projet). Plan en
  L93 ou CC (détecté ou demandé), converti en Lambert-93 (similitude locale si écart < 1 mm, sinon point par point),
  affiché sous l'épure ; calques choisis → bordures basses / hautes ou murs / franchissables, contrôlées comme
  celles du lot 2. Nouveaux fichiers : `giration/plan_dxf.py`, `giration/gui/outils_plan.py` ; champ
  `Projet.plan_dxf`. Version portée à 1.4.0 (NOUVEAUTES, LISEZMOI, aide).
- Vérifié : 89 tests passent (61 + 28 nouveaux), trois passages de suite. Essai réel sur le plan de Garrevaques
  (CC44, issu d'un PDF COVADIS vectorisé) : 8 852 objets lus en 1 s, superposition exacte sur l'ortho IGN, conflits
  roues / bordures détectés. `test_fenetre_plan` sauvegarde puis rend les réglages Qt (vue, géométrie) : sans cela
  `test_fenetre_lot2::test_points_de_relecture` dépend du zoom laissé par un test précédent (fragilité existante).
- En suspens : relecture par Gemini / Antigravity (points ci-dessous) ; essai de l'exe sur le PC de YannFR81 avec
  le DWG d'origine exporté en DXF.
- Points de relecture proposés : recollage des segments (`shapely.set_precision` 5 mm puis `line_merge`) ; côté
  interdit d'une bordure de plan découpée en nombreux petits morceaux ; calques proposés d'après le nom (MOTIFS) ;
  rechargement du plan à l'annulation (Ctrl+Z) ; cartouche à l'origine écarté.
- Question pour YannFR81 : numéro 1.4.0 et nom « lot 3 » à valider ; fusion dans `giration-python-1.3.0` ou
  branche de version 1.4 ? Mentionner cette fonction dans l'issue CEREMA #2 (elle existait dans Giration 3.3).

## 2026-11-14 — Claude — branche contexte-ia
- Fait : création de `AGENTS.md`, `CLAUDE.md` (import de `AGENTS.md`) et de ce journal.
- En suspens : premier tour de relecture croisée à lancer.
