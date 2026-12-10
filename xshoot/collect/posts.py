"""Collecte des posts publiés à J-2 (engagement à peu près stabilisé), sans texte.

Le fournisseur ignore `until:` : seuls les posts créés dans [J-2 00:00, J-1 00:00) UTC sont
gardés, si bien que chaque post est mesuré exactement 2 jours après le jour de sa publication.
Les retweets sont écartés (le fournisseur leur prête les compteurs du post d'origine)."""
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from xshoot.candidats import Candidat
from xshoot.collect import RapportEtape, entier_positif
from xshoot.store import append_rows, read_rows
from xshoot.treg import TregError

ENDPOINT = "treg.x.search.posts"
MAX_PAGES = 5
COLONNES = ["date_mesure", "handle", "post_id", "cree_utc", "est_reponse", "likes", "retweets",
            "citations", "reponses", "vues", "favoris", "abonnes_auteur", "langue", "url",
            "fournisseur"]
# colonne CSV -> champ du post
COMPTEURS = {"likes": "likeCount", "retweets": "retweetCount", "citations": "quoteCount",
             "reponses": "replyCount", "vues": "viewCount", "favoris": "bookmarkCount",
             "abonnes_auteur": "authorFollowers"}
TEXTES = {"langue": "lang", "url": "url"}


class ValeurIllisible(ValueError):
    def __init__(self, champ: str):
        super().__init__(champ)
        self.champ = champ


def _texte(valeur) -> str:
    return "" if valeur is None else str(valeur)


def _compteur(post: dict, champ: str) -> str:
    """Compteur entier positif ou nul, "" si absent ; sinon ValeurIllisible."""
    v = post.get(champ)
    if v is None:
        return ""
    n = entier_positif(v)
    if n is None:
        raise ValeurIllisible(champ)
    return str(n)


def _creation(post: dict) -> datetime:
    v = post.get("createdUtc")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            return datetime.fromtimestamp(v, timezone.utc)
        except (OverflowError, OSError, ValueError):
            pass
    raise ValeurIllisible("createdUtc")


def _ligne(post: dict, cree: datetime, jour: date, handle: str, fournisseur: str) -> dict:
    ligne = {
        "date_mesure": jour.isoformat(), "handle": handle, "post_id": _texte(post.get("id")),
        "cree_utc": cree.isoformat(), "est_reponse": _texte(post.get("isReply")),
        "fournisseur": fournisseur,
    }
    for colonne, champ in COMPTEURS.items():
        ligne[colonne] = _compteur(post, champ)
    for colonne, champ in TEXTES.items():
        ligne[colonne] = _texte(post.get(champ))
    return ligne


def _est_retweet(post: dict) -> bool:
    texte = post.get("text")
    return isinstance(texte, str) and texte.startswith("RT @")


def collecter_posts(client, candidats: list[Candidat], jour: date, mesures_dir: Path
                    ) -> tuple[RapportEtape, dict[str, list[dict]]]:
    """Retourne le rapport et, par handle, les lignes du jour (écrites maintenant ou déjà
    présentes) pour l'étape des réponses. BudgetEpuise n'est pas intercepté."""
    chemin = Path(mesures_dir) / "posts.csv"
    existantes = read_rows(chemin)
    vus = {r["post_id"] for r in existantes}
    par_handle: dict[str, list[dict]] = {}
    for r in existantes:
        if r["date_mesure"] == jour.isoformat():
            par_handle.setdefault(r["handle"], []).append(r)
    rapport = RapportEtape("posts")
    debut, fin = jour - timedelta(days=2), jour - timedelta(days=1)
    plage = (datetime.combine(debut, time(), timezone.utc),
             datetime.combine(fin, time(), timezone.utc))
    for c in candidats:
        if not c.actif or not c.handle:
            continue
        q = f"from:{c.handle} since:{debut} until:{fin} -filter:nativeretweets"
        nouvelles: list[dict] = []
        try:
            curseur = None
            for _ in range(MAX_PAGES):
                corps = {"q": q} if not curseur else {"q": q, "cursor": curseur}
                rep = client.call(ENDPOINT, body=corps)
                sortie = rep.body.get("output")
                sortie = sortie if isinstance(sortie, dict) else {}
                posts = sortie.get("posts")
                posts = posts if isinstance(posts, list) else []
                for p in posts:
                    if not isinstance(p, dict):
                        rapport.echecs += 1
                        rapport.erreurs.append(f"{c.handle} : élément illisible ignoré")
                        continue
                    pid = _texte(p.get("id"))
                    if not pid or pid in vus:
                        continue
                    if str(p.get("authorUsername") or "").lower() != c.handle.lower() \
                            or _est_retweet(p):
                        continue
                    try:
                        cree = _creation(p)
                        if not plage[0] <= cree < plage[1]:
                            continue          # hors J-2 : ni écrit ni marqué comme vu
                        ligne = _ligne(p, cree, jour, c.handle, rep.served_by or "")
                    except ValeurIllisible as e:
                        rapport.echecs += 1
                        rapport.erreurs.append(
                            f"{c.handle} : post {pid} ignoré (valeur illisible : {e.champ})")
                        continue
                    vus.add(pid)
                    nouvelles.append(ligne)
                curseur = sortie.get("next_cursor")
                if not posts or not curseur:
                    break
        except TregError as e:
            rapport.echecs += 1
            rapport.erreurs.append(f"{c.handle} : erreur Treg {e.status}")
        if nouvelles:
            append_rows(chemin, COLONNES, nouvelles)
            rapport.ok += len(nouvelles)
            par_handle.setdefault(c.handle, []).extend(nouvelles)
    return rapport, par_handle
