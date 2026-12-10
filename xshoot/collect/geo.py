"""Collecte de la géographie déclarée (agrégats seulement).

Les localisations brutes et les pseudos de citoyens ne vont que dans le RawStore privé ;
mesures/geo.csv ne reçoit que des comptages par candidat.
"""
from collections import Counter
from datetime import date
from pathlib import Path

from xshoot.candidats import Candidat
from xshoot.collect import RapportEtape
from xshoot.rawstore import RawStore
from xshoot.signals.geo import classer_localisation
from xshoot.store import append_rows, existing_keys
from xshoot.treg import TregError

EP_PROFIL = "anyapi.x.user.profile"
EP_ABONNES = "anyapi.twitter.followers"
EP_ABONNES_TIKHUB = "tikhub.x.twitter-web-fetch-user-followers"
LIMITE_ABONNES = 200
PROFILS_MIN = 5   # en deçà, pas de ligne : une répartition sur moins de 5 profils ne dit rien
COLONNES = ["date_mesure", "handle", "source", "n", "france", "etranger", "non_renseigne",
            "fantaisiste", "pays"]


def _agreger(localisations: list[str]) -> dict:
    cats: Counter[str] = Counter()
    pays: Counter[str] = Counter()
    for texte in localisations:
        cat, nom = classer_localisation(texte)
        cats[cat] += 1
        if cat == "etranger" and nom:
            pays[nom] += 1
    return {
        "n": len(localisations), "france": cats["france"], "etranger": cats["etranger"],
        "non_renseigne": cats["non_renseigne"], "fantaisiste": cats["fantaisiste"],
        "pays": ";".join(f"{k}:{v}" for k, v in sorted(pays.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


def _ecrire(chemin: Path, jour: date, handle: str, source: str, localisations: list[str],
            rapport: RapportEtape) -> None:
    """Écrit la ligne d'agrégats si l'échantillon compte au moins PROFILS_MIN profils."""
    if len(localisations) < PROFILS_MIN:
        rapport.echecs += 1
        rapport.erreurs.append(f"{handle} : moins de {PROFILS_MIN} profils pour la géographie")
        return
    ligne = {"date_mesure": jour.isoformat(), "handle": handle, "source": source,
             **_agreger(localisations)}
    append_rows(chemin, COLONNES, [ligne])
    rapport.ok += 1


def _localisation(valeur) -> str | None:
    """Texte de localisation ("" si absent) ; None si la valeur n'est pas un texte."""
    if valeur is None:
        return ""
    return valeur if isinstance(valeur, str) else None


def collecter_geo_reponses(client, auteurs_par_handle: dict[str, list[str]], jour: date,
                           mesures_dir: Path, raw: RawStore) -> RapportEtape:
    """Classe la localisation d'un échantillon d'auteurs de réponses. BudgetEpuise propage."""
    chemin = Path(mesures_dir) / "geo.csv"
    deja = existing_keys(chemin, ("date_mesure", "handle", "source"))
    rapport = RapportEtape("geo_reponses")
    for handle, auteurs in auteurs_par_handle.items():
        if not auteurs or (jour.isoformat(), handle, "reponses") in deja:
            continue
        localisations: list[str] = []
        en_echec = 0
        for auteur in auteurs:
            corps = {"handle": auteur}
            try:
                rep = client.call(EP_PROFIL, body=corps)
            except TregError:
                en_echec += 1
                continue
            raw.ecrire(jour, EP_PROFIL, corps, rep.body)
            sortie = rep.body.get("output") or {}
            if not isinstance(sortie, dict):
                en_echec += 1
                continue
            data = sortie.get("data") if sortie.get("found") else None
            loc = _localisation(data.get("location")) if isinstance(data, dict) else ""
            if loc is None:
                en_echec += 1
                continue
            localisations.append(loc)
        if en_echec:
            rapport.echecs += 1
            rapport.erreurs.append(f"{handle}: {en_echec} profils en échec")
        if localisations:
            _ecrire(chemin, jour, handle, "reponses", localisations, rapport)
    return rapport


def _liste_avec_location(noeud):
    """Première liste de dictionnaires portant une clé `location`, en parcours en profondeur."""
    if isinstance(noeud, list):
        if any(isinstance(x, dict) and "location" in x for x in noeud):
            return [x for x in noeud if isinstance(x, dict)]
        for x in noeud:
            trouve = _liste_avec_location(x)
            if trouve is not None:
                return trouve
    elif isinstance(noeud, dict):
        for v in noeud.values():
            trouve = _liste_avec_location(v)
            if trouve is not None:
                return trouve
    return None


def _abonnes(client, raw: RawStore, jour: date, handle: str) -> list[dict]:
    corps = {"username": handle, "limit": LIMITE_ABONNES}
    rep = client.call(EP_ABONNES, body=corps)
    raw.ecrire(jour, EP_ABONNES, corps, rep.body)
    sortie = rep.body.get("output") or {}
    if sortie.get("found"):
        return [x for x in (sortie.get("data") or []) if isinstance(x, dict)]
    query = {"screen_name": handle}
    rep = client.call(EP_ABONNES_TIKHUB, query=query)
    raw.ecrire(jour, EP_ABONNES_TIKHUB, query, rep.body)
    return _liste_avec_location(rep.body) or []


def collecter_geo_abonnes(client, candidats: list[Candidat], jour: date, mesures_dir: Path,
                          raw: RawStore) -> RapportEtape:
    """Le lundi seulement : une page d'abonnés visibles par candidat. BudgetEpuise propage."""
    rapport = RapportEtape("geo_abonnes")
    if jour.weekday() != 0:
        return rapport
    chemin = Path(mesures_dir) / "geo.csv"
    deja = existing_keys(chemin, ("date_mesure", "handle", "source"))
    for c in candidats:
        if not c.actif or not c.handle or (jour.isoformat(), c.handle, "abonnes") in deja:
            continue
        try:
            abonnes = _abonnes(client, raw, jour, c.handle)
        except TregError as e:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : erreur Treg {e.status}")
            continue
        if not abonnes:
            continue
        localisations = [_localisation(a.get("location")) for a in abonnes]
        illisibles = localisations.count(None)
        if illisibles:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : {illisibles} abonnés illisibles ignorés")
        _ecrire(chemin, jour, c.handle, "abonnes", [l for l in localisations if l is not None],
                rapport)
    return rapport
