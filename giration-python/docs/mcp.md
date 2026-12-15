# Serveur MCP de Giration

Le serveur MCP permet à un agent (Claude, Antigravity…) de piloter le moteur de Giration : bibliothèque de
véhicules, calcul d’une épure, plans DXF du projet, contrôle d’un trajet contre les bordures du plan. Il appelle
directement le moteur Python, sans l’interface graphique.

## Installer et lancer

```
pip install -e ".[mcp]"          # dans giration-python/ ; SDK mcp 2.x
python -m giration.serveur_mcp   # serveur en stdio (ou la commande giration-mcp)
```

### Exécutable Windows (sans Python)

```
pyinstaller --noconfirm giration_mcp.spec                               # dist/giration-mcp.exe (console, stdio)
python outils/creer_mcpb.py dist/giration-mcp.exe dist/giration.mcpb    # extension Claude Desktop
```

`giration.mcpb` s’installe dans Claude Desktop par Paramètres → Extensions, en y glissant le fichier (le double-clic
ne suffit pas sur tous les postes). Pour un autre client, déclarer `giration-mcp.exe` comme commande, sans argument.
`giration-mcp.exe --version` affiche la version et sort.

## Déclarer le serveur

**Le plus simple, avec l’exécutable Windows :** dans Giration, menu **? → Connecter une IA (MCP)…**, bouton
**Copier pour mon IA**, puis coller le texte dans l’IA de son choix (Claude, Antigravity, Cursor…) : elle ajoute
elle-même le serveur, ou explique quoi faire. Au premier clic, Giration copie `giration-mcp.exe` dans le **dossier du
connecteur**, `C:\Outils\Giration` par défaut (**Choisir…** pour un autre dossier, retenu ensuite) : le chemin donné à
l’IA ne change plus d’une version à l’autre. Après une mise à jour de Giration, **Mettre à jour le connecteur** y
recopie le nouvel exe (quitter d’abord l’IA qui l’utilise).

Depuis les sources :

**Claude Code** (une fois, dans un terminal) :

```
claude mcp add giration -- C:\chemin\vers\python.exe -m giration.serveur_mcp
```

**Claude Desktop** (`claude_desktop_config.json`) et **Antigravity** (`mcp_config.json`), section `mcpServers` :

```json
{
  "mcpServers": {
    "giration": {
      "command": "C:\\chemin\\vers\\python.exe",
      "args": ["-m", "giration.serveur_mcp"]
    }
  }
}
```

`python.exe` est celui d’un environnement où Giration est installé avec `pip install -e ".[mcp]"` : le serveur se
lance alors de n’importe quel dossier (tous les clients ne prennent pas en charge la clé `cwd`).

## Outils

| Outil | Rôle |
|---|---|
| `a_propos` | Logiciel, version, origine CEREMA, auteur du portage, version du socle (commun à tous les serveurs) |
| `vehicules` | Liste ou recherche dans la bibliothèque de véhicules |
| `fiche_vehicule` | Dimensions, braquage, rayon minimal du tracé, rayons en régime permanent |
| `calculer_trace` | Épure sur un tracé décrit morceau par morceau (droites, arcs), sans fichier |
| `calculer_dxf` | Épures des tracés d’un DXF et fichiers écrits (DXF, KML, GeoJSON, JSON, TXT) |
| `lire_plan_dxf` | Plan DXF du projet : système (Lambert-93, CC), calage, objets écartés, calques et contrôle proposé |
| `controler_trajet_sur_plan` | Trajet dessiné dans le plan (calque GIR_AXE) contrôlé contre ses bordures et obstacles |
| `valider_moteur` | Contrôles de précision du moteur |

Les chemins sont absolus. Aucun fichier existant n’est remplacé sans `ecraser=True`. Les erreurs sont rendues en
français, sans trace Python.

## Pilotage direct de la fenêtre ouverte

Comme IngeTrazo, l’IA peut agir **dans la fenêtre de Giration ouverte** sur le même ordinateur : ce qu’elle fait
s’affiche tout de suite, et chaque action est une étape de l’historique « IA : … », annulable par Ctrl+Z.

| Outil | Rôle |
|---|---|
| `fenetre_etat` | Projet, plan DXF et calques, variantes, véhicule, tracé, verdict affiché, conflits, mesures |
| `fenetre_importer_plan_dxf` | Importe le plan DXF du projet (contrôles proposés ou imposés, calques masqués) |
| `fenetre_calques_plan_dxf` | Masque / affiche des calques, change ce qui est contrôlé |
| `fenetre_retirer_plan_dxf` | Retire le plan |
| `fenetre_vehicule` | Véhicule de la variante active |
| `fenetre_tracer` | Trajet (départ, sommets, arrivée ; rayons imposés) en Lambert-93 ou CC, puis verdict |
| `fenetre_nouvelle_variante`, `fenetre_choisir_variante` | Comparer plusieurs véhicules ou trajets |
| `fenetre_annuler`, `fenetre_retablir`, `fenetre_centrer` | Comme Ctrl+Z, Ctrl+Y, centrer la vue |
| `fenetre_capture` | Image PNG de la fenêtre |

Fonctionnement : Giration ouvert écoute sur la boucle locale (127.0.0.1, port libre) et s’annonce par un fichier
(port et jeton secret) dans `%LOCALAPPDATA%\Giration\pont` ; le serveur MCP le lit et envoie ses requêtes avec le
jeton. Rien n’est accessible depuis le réseau ; une page web ne connaît pas le jeton. Le pilotage se coupe par le
menu **? → Autoriser le pilotage par une IA**. Aucun outil n’ouvre de fenêtre de dialogue ; si l’utilisateur en a
une ouverte, la requête est refusée avec un message clair.

## Structure commune aux serveurs MCP des logiciels du CEREMA

Tous les portages de YannFR81 (Giration, StructUrb, Girabase…) ont la même structure, pour qu’un serveur se
duplique d’un logiciel à l’autre :

```
<paquet>/serveur_mcp/
  socle.py      identique dans chaque dépôt (VERSION_SOCLE en tête)
  outils.py     propre au logiciel : fonctions Python pures, sans import de mcp, qui rendent des dict ;
                la liste OUTILS à la fin ; erreurs prévues : ErreurOutil (message en français)
  serveur.py    fiche Logiciel (nom, version, origine, description, instructions, dépôt) et main()
  __main__.py   python -m <paquet>.serveur_mcp
tests/test_mcp.py   empreinte du socle, outils appelés en direct, puis à travers le SDK mcp
docs/mcp.md         ce plan : installer, déclarer, outils, structure commune
```

Conventions :

- SDK `mcp` 2.x (`MCPServer`), transport stdio ; dépendance facultative `[mcp]` ;
- noms des outils en français, sans préfixe (le client les range déjà sous le nom du serveur) ; la docstring de
  chaque fonction sert de description à l’agent ;
- paramètres communs : `chemin` (fichier d’entrée), `dossier_sortie`, `ecraser`, `systeme` (L93, CC42…CC50) ;
- résultats communs quand ils ont un sens : `verdict`, `mesures`, `alertes`, `fichiers`, `rapport` ;
- textes en français, apostrophe typographique ’.

### Mettre à jour le socle

La référence est `giration/serveur_mcp/socle.py`. Pour la changer :

1. modifier le fichier dans Giration et augmenter `VERSION_SOCLE` ;
2. calculer la nouvelle empreinte (SHA-256 du fichier avec des fins de ligne LF) et l’ajouter à `EMPREINTES_SOCLE`
   dans `tests/test_mcp.py` ;
3. recopier `socle.py` et le dictionnaire `EMPREINTES_SOCLE` dans les autres dépôts.

Le test `test_socle_copie_conforme` échoue si une copie a été retouchée ou n’a pas été mise à jour.
