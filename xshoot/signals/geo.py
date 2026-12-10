"""Classification des localisations de profil saisies librement."""
import csv
from functools import lru_cache
from importlib import resources

from xshoot.signals.texte import mots


def _data(nom: str) -> str:
    return resources.files("xshoot.signals").joinpath("data", nom).read_text(encoding="utf-8")


def _phrase(s: str) -> str:
    return " " + " ".join(mots(s)) + " "


@lru_cache(maxsize=1)
def _lieux_fr() -> tuple[str, ...]:
    return tuple(_phrase(ligne) for ligne in _data("lieux_fr.txt").splitlines()
                 if ligne.strip() and not ligne.startswith("#"))


@lru_cache(maxsize=1)
def _pays() -> tuple[tuple[str, tuple[str, ...]], ...]:
    sortie = []
    for ligne in csv.DictReader(_data("pays.csv").splitlines()):
        noms = [ligne["nom_fr"], *ligne["alias"].split("|")]
        sortie.append((ligne["nom_fr"], tuple(_phrase(a) for a in noms if a.strip())))
    return tuple(sortie)


def classer_localisation(texte: str) -> tuple[str, str | None]:
    """(catégorie, pays) ; catégorie ∈ france | etranger | non_renseigne | fantaisiste."""
    if not texte.strip():
        return "non_renseigne", None
    p = _phrase(texte)
    if " france " in p or any(lieu in p for lieu in _lieux_fr()):
        return "france", None
    for nom, alias in _pays():
        if any(a in p for a in alias):
            return "etranger", nom
    return "fantaisiste", None
