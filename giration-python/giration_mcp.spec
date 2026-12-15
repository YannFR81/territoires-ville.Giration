# -*- mode: python ; coding: utf-8 -*-
# Spécification PyInstaller : construit dist/giration-mcp.exe, serveur MCP de Giration en console (stdio, sans Qt).
# Utilisation : pyinstaller --noconfirm giration_mcp.spec   (environnement avec requirements.txt et « mcp>=2,<3 »)
# Puis, pour l'extension Claude Desktop : python outils/creer_mcpb.py dist/giration-mcp.exe dist/giration.mcpb
from PyInstaller.utils.hooks import collect_submodules

# Le SDK mcp 2.x charge une partie de ses modules dynamiquement (transports, types, pydantic) : on les embarque tous.
# Sa ligne de commande (mcp.cli, qui demande typer) ne sert pas au serveur.
CACHES = (collect_submodules("mcp", filter=lambda n: not n.startswith("mcp.cli"))
          + collect_submodules("mcp_types") + collect_submodules("pydantic")
          + collect_submodules("anyio") + ["giration.serveur_mcp.outils", "giration.gui.contraintes"])

a = Analysis(
    ["lancer_mcp.py"],
    pathex=["."],
    binaries=[],
    datas=[("giration/ressources/bibliotheque-vehicules.json", "giration/ressources"), ("LICENSE", ".")],
    hiddenimports=CACHES,
    hookspath=[],
    runtime_hooks=[],
    excludes=["PySide6", "shiboken6", "tkinter", "matplotlib", "PIL", "pytest", "IPython", "scipy",
              "pandas", "giration.gui.fenetre", "giration.gui.app", "giration.gui.carte", "giration.gui.outils_plan",
              "giration.gui.outils_lot2", "giration.apercu", "typer"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="giration-mcp",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    icon="giration/ressources/giration.ico",
    version="version_mcp.txt",
)
