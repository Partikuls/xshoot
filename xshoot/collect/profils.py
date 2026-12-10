"""Collecte quotidienne : un instantané de profil par candidat actif et par jour."""
from datetime import date, datetime
from pathlib import Path

from xshoot.candidats import Candidat
from xshoot.collect import RapportEtape, entier_positif
from xshoot.store import append_rows, existing_keys
from xshoot.treg import TregError

ENDPOINT = "treg.x.user.profile"
COLONNES = ["date", "handle", "user_id", "abonnes", "abonnements", "posts", "certifie",
            "fournisseur", "call_id", "horodatage_utc"]


def _compteur_secondaire(valeur) -> int | str:
    """Abonnements, nombre de posts : valeur illisible ou absente -> cellule vide."""
    n = entier_positif(valeur)
    return "" if n is None else n


def collecter_profils(client, candidats: list[Candidat], jour: date, mesures_dir: Path,
                      maintenant: datetime) -> RapportEtape:
    """BudgetEpuise n'est pas intercepté : il interrompt l'étape."""
    chemin = Path(mesures_dir) / "profils.csv"
    deja = existing_keys(chemin, ("date", "handle"))
    rapport = RapportEtape("profils")
    for c in candidats:
        if not c.actif or not c.handle or (jour.isoformat(), c.handle) in deja:
            continue
        try:
            rep = client.call(ENDPOINT, body={"username": c.handle},
                              headers={"X-Treg-Route-Max-Cost": "0.01"})
        except TregError as e:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : erreur Treg {e.status}")
            continue
        sortie = rep.body.get("output")
        if sortie is not None and not isinstance(sortie, dict):
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : réponse du fournisseur illisible")
            continue
        sortie = sortie or {}
        if sortie.get("followers") is None:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : nombre d'abonnés absent de la réponse")
            continue
        abonnes = entier_positif(sortie["followers"])
        if abonnes is None:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : nombre d'abonnés illisible")
            continue
        user_id = str(sortie.get("user_id") or "")
        if c.user_id and user_id != c.user_id:
            rapport.echecs += 1
            rapport.erreurs.append(
                f"{c.handle} : user_id différent ({user_id} au lieu de {c.user_id})")
            continue
        append_rows(chemin, COLONNES, [{
            "date": jour.isoformat(), "handle": c.handle, "user_id": user_id,
            "abonnes": abonnes, "abonnements": _compteur_secondaire(sortie.get("following")),
            "posts": _compteur_secondaire(sortie.get("posts_count")),
            "certifie": sortie.get("is_verified", ""),
            "fournisseur": rep.served_by or "", "call_id": rep.call_id,
            "horodatage_utc": maintenant.isoformat(timespec="seconds"),
        }])
        rapport.ok += 1
    return rapport
