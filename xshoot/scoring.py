"""Scores robustes et pastilles : des mesures (mesures/*.csv, ajout seul) aux données du site.

Les scores sont recalculés à chaque génération ; la couleur d'une famille compare toujours les
7 derniers jours au passé propre du candidat (30 jours avant la fenêtre). Briques pures et règles
par famille : `xshoot.scoring_familles`.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from xshoot import METHODE_VERSION
from xshoot.candidats import Candidat
from xshoot.scoring_familles import (
    GEO_CATEGORIES, PARTS, Periodes, jour, langues, nombre, pastille, score_robuste,
    scores_abonnes, scores_engagement, scores_geo, scores_reponses,
)
from xshoot.store import read_rows

__all__ = ["FAMILLES", "FicheCandidat", "SiteData", "calculer", "cle_tri_anomalie",
           "gains_journaliers", "pastille", "ratios_post", "score_robuste"]

FAMILLES = ("abonnes", "engagement", "reponses", "geo")
SERIE_JOURS = 60


@dataclass
class FicheCandidat:
    candidat: Candidat
    abonnes: int | None
    pastilles: dict[str, str]
    score_max: dict[str, float | None]
    serie_gains: list[tuple[date, float | None]]
    jours_anormaux: set[date]
    posts: list[dict]
    posts_anormaux: set[str]
    reponses_7j: dict[str, float]
    reponses_moyenne_candidats: dict[str, float]
    geo_7j: dict[str, float]
    langues_7j: dict[str, float]
    evenements: list[tuple[date, str]]


@dataclass
class SiteData:
    fiches: list[FicheCandidat]
    genere_le: datetime
    methode_version: str


def _releves(lignes_profils: list[dict]) -> dict[date, float]:
    releves: dict[date, float] = {}
    for ligne in lignes_profils:
        d, abonnes = jour(ligne.get("date")), nombre(ligne.get("abonnes"))
        if d is not None and abonnes is not None:
            releves[d] = abonnes
    return releves


def gains_journaliers(lignes_profils: list[dict]) -> list[tuple[date, float | None]]:
    """Un gain par jour calendaire, du lendemain du premier relevé au dernier relevé.
    Un intervalle de N jours entre deux relevés (relevés manqués) répartit le gain sur N jours :
    un trou n'est jamais un pic d'un jour ni un 0."""
    releves = _releves(lignes_profils)
    jours = sorted(releves)
    serie: list[tuple[date, float | None]] = []
    for avant, apres in zip(jours, jours[1:]):
        n = (apres - avant).days
        gain = (releves[apres] - releves[avant]) / n
        serie.extend((avant + timedelta(days=i), gain) for i in range(1, n + 1))
    return serie


def jours_quotidiens(lignes_profils: list[dict]) -> set[date]:
    """Jours dont le gain est mesuré sur un intervalle d'un jour (relevés la veille et le jour)."""
    releves = _releves(lignes_profils)
    return {d for d in releves if d - timedelta(days=1) in releves}


LIKES_MIN = 20     # dénominateur minimal des ratios par like
VUES_MIN = 500     # dénominateur minimal du ratio par vue
LIKES_PAR_VUE_MAX = 0.2   # au-delà, vues jugées implausibles (artefact du fournisseur)


def _ratio(num: float | None, den: float | None, den_min: float = 0.0) -> float | None:
    if num is None or den is None or den <= 0 or den < den_min:
        return None
    return num / den


def ratios_post(ligne_post: dict) -> dict[str, float | None]:
    """Ratios d'un post ; None si un compteur manque, si le dénominateur est nul ou trop petit
    (likes < 20, vues < 500). Les vues sont tenues pour absentes (les deux ratios par vue valent
    None) si likes/vue > 0,2 : implausible (typique : 0,01–0,03), ce qui couvre vues < likes."""
    likes, vues = nombre(ligne_post.get("likes")), nombre(ligne_post.get("vues"))
    if likes is not None and vues is not None and likes > LIKES_PAR_VUE_MAX * vues:
        vues = None
    return {
        "likes_par_vue": _ratio(likes, vues, VUES_MIN),
        "retweets_par_like": _ratio(nombre(ligne_post.get("retweets")), likes, LIKES_MIN),
        "reponses_par_like": _ratio(nombre(ligne_post.get("reponses")), likes, LIKES_MIN),
        "vues_par_abonne": _ratio(vues, nombre(ligne_post.get("abonnes_auteur"))),
    }


def cle_tri_anomalie(f: FicheCandidat) -> tuple[int, int, float]:
    """(nb très inhabituel, nb inhabituel, pire score) — à trier en ordre décroissant.
    Sans aucun score, le pire score vaut -1 pour passer après un score nul."""
    valeurs = list(f.pastilles.values())
    scores = [s for s in f.score_max.values() if s is not None]
    return (valeurs.count("tres_inhabituel"), valeurs.count("inhabituel"),
            max(scores) if scores else -1.0)


# --- lecture des mesures ------------------------------------------------------------------------

def _par_handle(lignes: list[dict], col_date: str, aujourd_hui: date) -> dict[str, list[dict]]:
    """Lignes datées au plus tard `aujourd_hui`, groupées par handle (en minuscules)."""
    groupes: dict[str, list[dict]] = defaultdict(list)
    for ligne in lignes:
        d = jour(ligne.get(col_date))
        if d is not None and d <= aujourd_hui and ligne.get("handle"):
            groupes[ligne["handle"].lower()].append({**ligne, "_jour": d})
    return groupes


def _moyenne_ponderee(lignes: list[dict], cles: list[str]) -> dict[str, float]:
    resultat = {}
    for cle in cles:
        paires = [(nombre(l["n"]), nombre(l.get(cle))) for l in lignes]
        paires = [(n, v) for n, v in paires if n and v is not None]
        total = sum(n for n, _ in paires)
        if total > 0:
            resultat[cle] = sum(n * v for n, v in paires) / total
    return resultat


def _geo_7j(lignes: list[dict], per: Periodes) -> dict[str, float]:
    for source in ("reponses", "abonnes"):
        fen = [l for l in lignes if l.get("source") == source and per.fenetre(l["_jour"])
               and nombre(l.get("n"))]
        total = sum(nombre(l["n"]) for l in fen)
        if total > 0:
            return {c: sum(nombre(l.get(c)) or 0.0 for l in fen) / total for c in GEO_CATEGORIES}
    return {}


def _langues_7j(lignes: list[dict]) -> dict[str, float]:
    poids: dict[str, float] = defaultdict(float)
    total = 0.0
    for ligne in lignes:
        parts = langues(ligne.get("langues", ""))
        if parts:
            n = nombre(ligne["n"])
            total += n
            for code, part in parts.items():
                poids[code] += n * part
    return {code: p / total for code, p in poids.items()} if total else {}


AGE_POST_JOURS = 2   # chaque post est mesuré 2 jours après le jour de sa publication (UTC)


def _age_comparable(ligne: dict) -> bool:
    """Âge à la mesure (date_mesure − date de création, en jours calendaires) égal à 2."""
    cree = jour((ligne.get("cree_utc") or "")[:10])
    return cree is not None and (ligne["_jour"] - cree).days == AGE_POST_JOURS


def _posts_hors_reponses(lignes: list[dict]) -> list[dict]:
    """Posts dont `est_reponse` vaut "False" (statut inconnu exclu, comme pour la sélection des
    réponses), mesurés à âge comparable, un par post_id (première mesure retenue)."""
    vus: dict[str, dict] = {}
    for ligne in sorted(lignes, key=lambda l: l["_jour"]):
        if ligne.get("est_reponse") == "False" and ligne.get("post_id") and _age_comparable(ligne):
            vus.setdefault(ligne["post_id"], ligne)
    return list(vus.values())


def _evenements(path: Path, handle: str, debut: date, fin: date) -> list[tuple[date, str]]:
    resultat = []
    for ligne in read_rows(path):
        d = jour(ligne.get("date"))
        cible = (ligne.get("handle") or "").strip().lower()
        if d is not None and debut <= d <= fin and cible in ("", handle):
            resultat.append((d, (ligne.get("libelle") or "").strip()))
    return sorted(resultat)


# --- calcul -------------------------------------------------------------------------------------

def _fiche_vide(c: Candidat) -> FicheCandidat:
    return FicheCandidat(
        candidat=c, abonnes=None, pastilles={f: "insuffisant" for f in FAMILLES},
        score_max={f: None for f in FAMILLES}, serie_gains=[], jours_anormaux=set(), posts=[],
        posts_anormaux=set(), reponses_7j={}, reponses_moyenne_candidats={}, geo_7j={},
        langues_7j={}, evenements=[])


def _resumer(scores: list[float | None] | None) -> tuple[str, float | None]:
    if scores is None:
        return "insuffisant", None
    valides = [s for s in scores if s is not None]
    return pastille(scores), (max(valides) if valides else None)


def _fiche(c: Candidat, mesures: dict[str, dict[str, list[dict]]], evenements_path: Path,
           aujourd_hui: date, per: Periodes) -> FicheCandidat:
    if not c.handle:
        return _fiche_vide(c)
    h = c.handle.lower()
    profils = sorted(mesures["profils"].get(h, []), key=lambda l: l["_jour"])
    posts = _posts_hors_reponses(mesures["posts"].get(h, []))
    reponses = [l for l in mesures["reponses"].get(h, []) if (nombre(l.get("n")) or 0) > 0]
    geo = mesures["geo"].get(h, [])

    abonnes = nombre(profils[-1]["abonnes"]) if profils else None
    serie = gains_journaliers(profils)
    s_abonnes, jours_anormaux = scores_abonnes(serie, jours_quotidiens(profils), per,
                                               abonnes or 0.0)
    avec_ratios = [(l["_jour"], l["post_id"], ratios_post(l)) for l in posts]
    s_engagement, posts_anormaux = scores_engagement(avec_ratios, per)
    familles = {"abonnes": _resumer(s_abonnes), "engagement": _resumer(s_engagement),
                "reponses": _resumer(scores_reponses(reponses, per)),
                "geo": _resumer(scores_geo(geo, reponses, per))}
    if familles["engagement"][0] == "insuffisant":
        posts_anormaux = set()        # pas de post surligné à côté d'une pastille hachurée

    debut_serie = aujourd_hui - timedelta(days=SERIE_JOURS - 1)
    points = sorted(
        ({"post_id": l["post_id"], "cree_utc": l.get("cree_utc", ""), "url": l.get("url", ""),
          "likes_par_vue": r["likes_par_vue"], "anormal": l["post_id"] in posts_anormaux}
         for l, (d, _, r) in zip(posts, avec_ratios) if per.fenetre(d) or per.baseline(d)),
        key=lambda p: p["cree_utc"])
    fenetre_rep = [l for l in reponses if per.fenetre(l["_jour"])]
    return FicheCandidat(
        candidat=c, abonnes=int(abonnes) if abonnes is not None else None,
        pastilles={f: p for f, (p, _) in familles.items()},
        score_max={f: s for f, (_, s) in familles.items()},
        serie_gains=[(d, g) for d, g in serie if debut_serie <= d <= aujourd_hui],
        jours_anormaux=jours_anormaux, posts=points, posts_anormaux=posts_anormaux,
        reponses_7j=_moyenne_ponderee(fenetre_rep, PARTS), reponses_moyenne_candidats={},
        geo_7j=_geo_7j(geo, per), langues_7j=_langues_7j(fenetre_rep),
        evenements=_evenements(evenements_path, h, debut_serie, aujourd_hui))


def calculer(mesures_dir: Path, candidats: list[Candidat], evenements_path: Path,
             aujourd_hui: date) -> SiteData:
    mesures_dir = Path(mesures_dir)
    per = Periodes.depuis(aujourd_hui)
    mesures = {
        "profils": _par_handle(read_rows(mesures_dir / "profils.csv"), "date", aujourd_hui),
        "posts": _par_handle(read_rows(mesures_dir / "posts.csv"), "date_mesure", aujourd_hui),
        "reponses": _par_handle(read_rows(mesures_dir / "reponses.csv"), "date_mesure",
                                aujourd_hui),
        "geo": _par_handle(read_rows(mesures_dir / "geo.csv"), "date_mesure", aujourd_hui),
    }
    fiches = [_fiche(c, mesures, Path(evenements_path), aujourd_hui, per) for c in candidats]
    # Contexte (ne colore rien) : moyenne des candidats retenus qui ont des réponses mesurées.
    retenus = [f.reponses_7j for f in fiches if f.candidat.statut != "non_retenu" and f.reponses_7j]
    moyenne = {p: sum(r[p] for r in retenus if p in r) / n
               for p in PARTS if (n := sum(1 for r in retenus if p in r))}
    for f in fiches:
        f.reponses_moyenne_candidats = dict(moyenne)
    return SiteData(fiches=fiches, genere_le=datetime.now(timezone.utc),
                    methode_version=METHODE_VERSION)
