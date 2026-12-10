"""Lecture d'un fil de réponses TikHub et statistiques d'amplification."""
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from xshoot.signals.snowflake import date_creation_depuis_id
from xshoot.signals.texte import mots

_FORMAT_DATE = "%a %b %d %H:%M:%S %z %Y"
RAFALE_S = 300
SEUIL_JACCARD = 0.8
MOTS_MIN_DOUBLON = 4   # « Bravo Marine ! » répété n'est pas une campagne
CHIFFRES_PSEUDO_GENERE = 6   # pseudo « généré » : lettres puis au moins 6 chiffres
_PSEUDO_GENERE = re.compile(rf"[A-Za-z]+[0-9]{{{CHIFFRES_PSEUDO_GENERE},}}")


@dataclass(frozen=True)
class Reponse:
    id: str
    auteur_id: str
    auteur_handle: str
    auteur_image: str
    cree: datetime
    langue: str
    texte: str


@dataclass(frozen=True)
class StatsReponses:
    n: int
    part_moins_30j: float
    part_moins_90j: float
    part_anciens: float
    part_photo_defaut: float
    part_pseudo_genere: float
    part_dupliquees: float
    part_rafale_5min: float
    langues: dict[str, float]


def _date(s: str) -> datetime:
    return datetime.strptime(s, _FORMAT_DATE).astimezone(UTC)


def _lire_reponse(t) -> Reponse | None:
    """None si l'entrée est malformée (auteur, id ou date absents ou illisibles)."""
    try:
        auteur = t["author"]
        rest_id = str(auteur["rest_id"])
        rid = str(t["id"])
        if not rid.isdigit() or not rest_id.isdigit():
            return None
        return Reponse(
            id=rid,
            auteur_id=rest_id,
            auteur_handle=auteur.get("screen_name") or "",
            auteur_image=auteur.get("image") or "",
            cree=_date(t["created_at"]),
            langue=t.get("lang") or "und",
            texte=t.get("text") or "",
        )
    except (KeyError, TypeError, AttributeError, ValueError):
        return None


def parse_tikhub_thread(body: dict) -> tuple[datetime | None, list[Reponse], str | None]:
    """Date du post (None si le fournisseur l'omet ou si elle est illisible), réponses, curseur."""
    data = body["data"]
    reponses = []
    for t in data.get("thread") or []:
        r = _lire_reponse(t)
        if r is not None:
            reponses.append(r)
    try:
        post_cree = _date(data["created_at"])
    except (KeyError, TypeError, ValueError):
        post_cree = None
    return post_cree, reponses, data.get("cursor") or None


def _normaliser(texte: str) -> list[str]:
    sans_url = re.sub(r"https?://\S+", " ", texte)
    sans_mentions = re.sub(r"@\w+", " ", sans_url)
    return mots(sans_mentions)


def _signature(m: list[str]) -> frozenset:
    if len(m) < 3:
        return frozenset(m)
    return frozenset(tuple(m[i:i + 3]) for i in range(len(m) - 2))


def _jaccard(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b)


def _dupliquees(reponses: list[Reponse]) -> int:
    """Réponses quasi identiques à celle d'un autre auteur. Les textes de moins de 4 mots
    (après normalisation) ne peuvent ni être doublon ni en rendre un autre doublon."""
    sigs = []
    for r in reponses:
        m = _normaliser(r.texte)
        sigs.append((r.auteur_id, _signature(m) if len(m) >= MOTS_MIN_DOUBLON else frozenset()))
    n = 0
    for i, (auteur, sig) in enumerate(sigs):
        if not sig:
            continue
        if any(j != i and a != auteur and s and _jaccard(sig, s) >= SEUIL_JACCARD
               for j, (a, s) in enumerate(sigs)):
            n += 1
    return n


def stats_reponses(post_cree: datetime | None, reponses: list[Reponse]) -> StatsReponses:
    n = len(reponses)
    if n == 0:
        return StatsReponses(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, {})
    moins_30 = moins_90 = anciens = photo = pseudo = rafale = 0
    for r in reponses:
        creation = date_creation_depuis_id(r.auteur_id)
        if creation is None:
            anciens += 1
        else:
            age_jours = (r.cree - creation).total_seconds() / 86400
            moins_30 += age_jours < 30
            moins_90 += age_jours < 90
        photo += "default_profile_images" in r.auteur_image
        pseudo += _PSEUDO_GENERE.fullmatch(r.auteur_handle) is not None
        rafale += post_cree is not None and (r.cree - post_cree).total_seconds() <= RAFALE_S
    langues = Counter(r.langue for r in reponses)
    return StatsReponses(
        n=n,
        part_moins_30j=moins_30 / n,
        part_moins_90j=moins_90 / n,
        part_anciens=anciens / n,
        part_photo_defaut=photo / n,
        part_pseudo_genere=pseudo / n,
        part_dupliquees=_dupliquees(reponses) / n,
        part_rafale_5min=rafale / n,
        langues={k: v / n for k, v in langues.items()},
    )
