"""Normalisation de texte partagée (minuscules, sans accents)."""
import re
import unicodedata


def sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def mots(s: str) -> list[str]:
    """Minuscules, sans accents, ponctuation → séparateur ; liste de mots alphanumériques."""
    return re.findall(r"[a-z0-9]+", sans_accents(s.lower()))
