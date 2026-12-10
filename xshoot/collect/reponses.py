"""Collecte des réponses aux 2 posts les plus commentés de chaque candidat.

Seuls des agrégats vont dans mesures/reponses.csv ; les corps bruts (qui contiennent des
pseudos de citoyens) vont uniquement dans le RawStore privé.
"""
import random
from datetime import date, datetime
from pathlib import Path

from xshoot.collect import RapportEtape
from xshoot.rawstore import RawStore
from xshoot.signals.reponses import Reponse, parse_tikhub_thread, stats_reponses
from xshoot.store import append_rows, existing_keys
from xshoot.treg import TregError

ENDPOINT = "tikhub.x.twitter-web-fetch-post-comments"
MAX_PAGES = 3
POSTS_PAR_CANDIDAT = 2
REPONSES_MIN = 10   # en deçà, pas de ligne : des parts sur moins de 10 réponses ne disent rien
COLONNES = ["date_mesure", "handle", "post_id", "n", "part_moins_30j", "part_moins_90j",
            "part_anciens", "part_photo_defaut", "part_pseudo_genere", "part_dupliquees",
            "part_rafale_5min", "langues"]


def _nb_reponses(ligne: dict) -> int:
    try:
        return int(ligne.get("reponses") or 0)
    except ValueError:
        return 0


def _selection(posts: list[dict]) -> list[dict]:
    candidats = [p for p in posts if p.get("est_reponse") == "False" and _nb_reponses(p) > 0]
    candidats.sort(key=lambda p: (_nb_reponses(p), int(p["post_id"])), reverse=True)
    return candidats[:POSTS_PAR_CANDIDAT]


def _date_post(ligne: dict) -> datetime | None:
    """Date de création du post d'après posts.csv (cree_utc), None si absente ou illisible."""
    try:
        return datetime.fromisoformat(ligne["cree_utc"]) if ligne.get("cree_utc") else None
    except ValueError:
        return None


def _part(x: float) -> str:
    return str(round(x, 4))


def _ligne(jour: date, handle: str, post_id: str, post_cree, reponses: list[Reponse]) -> dict:
    s = stats_reponses(post_cree, reponses)
    langues = ";".join(f"{k}:{_part(v)}" for k, v in
                       sorted(s.langues.items(), key=lambda kv: (-kv[1], kv[0])))
    return {"date_mesure": jour.isoformat(), "handle": handle, "post_id": post_id, "n": s.n,
            "part_moins_30j": _part(s.part_moins_30j), "part_moins_90j": _part(s.part_moins_90j),
            "part_anciens": _part(s.part_anciens), "part_photo_defaut": _part(s.part_photo_defaut),
            "part_pseudo_genere": _part(s.part_pseudo_genere),
            "part_dupliquees": _part(s.part_dupliquees),
            "part_rafale_5min": _part(s.part_rafale_5min), "langues": langues}


def _recuperer(client, raw: RawStore, jour: date, post_id: str):
    """Parcourt jusqu'à MAX_PAGES pages ; renvoie (date du post, réponses dédupliquées)."""
    vues: dict[str, Reponse] = {}
    post_cree = None
    query = {"tweet_id": post_id}
    for _ in range(MAX_PAGES):
        rep = client.call(ENDPOINT, query=query)
        raw.ecrire(jour, ENDPOINT, query, rep.body)
        cree, page, curseur = parse_tikhub_thread(rep.body)
        post_cree = post_cree or cree
        for r in page:
            vues.setdefault(r.id, r)
        if not page or not curseur:
            break
        query = {"tweet_id": post_id, "cursor": curseur}
    return post_cree, list(vues.values())


def collecter_reponses(client, posts_par_handle: dict[str, list[dict]], jour: date,
                       mesures_dir: Path, raw: RawStore, auteurs_par_handle: int = 7
                       ) -> tuple[RapportEtape, dict[str, list[str]]]:
    """Renvoie le rapport et, par candidat, un échantillon de pseudos d'auteurs pour l'étape
    de géographie. Ces pseudos restent en mémoire : jamais écrits dans mesures/.
    BudgetEpuise n'est pas intercepté."""
    chemin = Path(mesures_dir) / "reponses.csv"
    deja = existing_keys(chemin, ("date_mesure", "handle", "post_id"))
    rapport = RapportEtape("reponses")
    echantillons: dict[str, list[str]] = {}
    for handle, posts in posts_par_handle.items():
        pseudos: set[str] = set()
        for p in _selection(posts):
            if (jour.isoformat(), handle, p["post_id"]) in deja:
                continue
            try:
                cree_corps, reponses = _recuperer(client, raw, jour, p["post_id"])
            except TregError as e:
                rapport.echecs += 1
                rapport.erreurs.append(f"{handle} : erreur Treg {e.status}")
                continue
            except (KeyError, TypeError, AttributeError):
                rapport.echecs += 1
                rapport.erreurs.append(f"{handle} : réponse du fournisseur illisible")
                continue
            if not reponses:
                rapport.echecs += 1
                rapport.erreurs.append(
                    f"{handle} : aucune réponse récupérée pour {p['post_id']}")
                continue
            if len(reponses) < REPONSES_MIN:
                rapport.echecs += 1
                rapport.erreurs.append(
                    f"{handle} : moins de {REPONSES_MIN} réponses pour {p['post_id']}")
                continue
            post_cree = _date_post(p) or cree_corps
            append_rows(chemin, COLONNES, [_ligne(jour, handle, p["post_id"], post_cree, reponses)])
            rapport.ok += 1
            pseudos.update(r.auteur_handle for r in reponses if r.auteur_handle)
        if pseudos:
            k = min(auteurs_par_handle, len(pseudos))
            echantillons[handle] = random.Random(f"{jour}{handle}").sample(sorted(pseudos), k)
    return rapport, echantillons
