"""Réglages communs aux tests : les fenêtres ouvertes par les tests s'annoncent aux IA dans un dossier temporaire,
jamais dans celui de l'utilisateur (où une IA connectée les prendrait pour son Giration)."""
import os
import tempfile

os.environ.setdefault("GIRATION_PONT_DOSSIER", tempfile.mkdtemp(prefix="giration-pont-tests-"))
