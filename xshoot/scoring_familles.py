"""Briques pures du calcul des scores : lecture prudente des valeurs, périodes, score robuste,
z de deux proportions, et score de chaque famille d'indices.

Principe de prudence : une valeur absente, vide ou nulle au dénominateur n'est jamais remplacée
par 0 ; elle est exclue. Une famille sans historique propre suffisant est « insuffisant ».
"""
import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from xshoot.config import (
    BASELINE_JOURS, FENETRE_JOURS, HISTORIQUE_MIN_JOURS, SEUIL_ORANGE, SEUIL_ROUGE,
)

HISTORIQUE_MIN_POINTS = 5        # en deçà, score_robuste ne conclut pas
# Engagement : médiane des posts de la fenêtre comparée aux posts de la baseline.
RATIO_FENETRE_MIN = 3            # posts de la fenêtre où le ratio est défini
RATIO_BASELINE_MIN = 10          # posts de la baseline où le ratio est défini (Review Focus 3)
REPONSES_POSTS_FENETRE_MIN = 2   # posts distincts mesurés dans la fenêtre (qui répond)
GEO_JOURS_FENETRE_MIN = 2        # dates distinctes dans la fenêtre (géographie)
# Tests de proportions groupés (qui répond, géographie) : planchers d'échantillon et d'effet.
N_FENETRE_MIN = 30               # somme des n sur la fenêtre
N_BASELINE_MIN = 50              # somme des n sur la baseline
EFFET_MIN = 0.05                 # écart de proportions en deçà duquel le score vaut 0
OCCURRENCES_MIN = 5              # cas dans la fenêtre en deçà desquels le score vaut 0
# Échelles minimales des scores robustes (aucun score ne peut être infini).
ABONNES_ECHELLE_MIN = 5.0        # abonnés/jour
ABONNES_ECHELLE_RELATIVE = 0.0001  # × abonnés actuels
RATIO_ECHELLE_RELATIVE = 0.10    # × |médiane de la baseline du ratio|
# Parts « qui répond » scorées : les 6 indicateurs du §5.2 ; part_anciens est affichée, pas scorée.
PARTS_SCOREES = ["part_moins_30j", "part_moins_90j", "part_photo_defaut", "part_pseudo_genere",
                 "part_dupliquees", "part_rafale_5min"]
PARTS = PARTS_SCOREES[:2] + ["part_anciens"] + PARTS_SCOREES[2:]
GEO_CATEGORIES = ["france", "etranger", "non_renseigne", "fantaisiste"]


# --- lecture prudente ---------------------------------------------------------------------------

def nombre(valeur) -> float | None:
    """Nombre fini, ou None si vide / illisible / infini."""
    try:
        x = float(valeur)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def jour(valeur) -> date | None:
    try:
        return date.fromisoformat(str(valeur).strip())
    except ValueError:
        return None


def langues(texte: str) -> dict[str, float]:
    """`fr:0.9474;qme:0.0526` -> {"fr": 0.9474, "qme": 0.0526} ; entrées illisibles ignorées."""
    parts: dict[str, float] = {}
    for morceau in (texte or "").split(";"):
        code, _, part = morceau.partition(":")
        valeur = nombre(part)
        if code.strip() and valeur is not None:
            parts[code.strip()] = parts.get(code.strip(), 0.0) + valeur
    return parts


def langue_comptable(code: str) -> bool:
    """Exclut `und`, `zxx` et les pseudo-codes X (`qme`, `qht`, `qam`… : tout code en `q`)."""
    return code not in ("und", "zxx") and not code.startswith("q")


# --- périodes -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Periodes:
    fenetre_debut: date
    fin: date
    baseline_debut: date
    baseline_fin: date

    @classmethod
    def depuis(cls, aujourd_hui: date) -> "Periodes":
        debut = aujourd_hui - timedelta(days=FENETRE_JOURS - 1)
        return cls(fenetre_debut=debut, fin=aujourd_hui,
                   baseline_debut=debut - timedelta(days=BASELINE_JOURS),
                   baseline_fin=debut - timedelta(days=1))

    def fenetre(self, d: date) -> bool:
        return self.fenetre_debut <= d <= self.fin

    def baseline(self, d: date) -> bool:
        return self.baseline_debut <= d <= self.baseline_fin


# --- statistiques -------------------------------------------------------------------------------

def score_robuste(x: float, historique: list[float], echelle_min: float = 0.0) -> float | None:
    """|x − médiane| / échelle, échelle = max(1,4826 × MAD, 1,2533 × écart absolu moyen à la
    médiane, echelle_min). None si moins de 5 points, ou si l'échelle est nulle et x ≠ médiane
    (on ne conclut pas) : un score n'est jamais infini."""
    if len(historique) < HISTORIQUE_MIN_POINTS:
        return None
    mediane = statistics.median(historique)
    ecarts = [abs(h - mediane) for h in historique]
    echelle = max(1.4826 * statistics.median(ecarts), 1.2533 * sum(ecarts) / len(ecarts),
                  echelle_min)
    if echelle <= 0:
        return 0.0 if x == mediane else None
    return abs(x - mediane) / echelle


def pastille(scores: list[float | None]) -> str:
    valides = [s for s in scores if s is not None]
    if not valides:
        return "insuffisant"
    pire = max(valides)
    if pire >= SEUIL_ROUGE:
        return "tres_inhabituel"
    if pire >= SEUIL_ORANGE:
        return "inhabituel"
    return "habituel"


def z_deux_proportions(x1: float, n1: float, x2: float, n2: float) -> float | None:
    """|z| du test de deux proportions à variance poolée (n1, n2 > 0). Écart < 5 points -> 0 ;
    proportion poolée dégénérée (0 ou 1) -> 0 si égales, sinon None. Jamais infini."""
    p1, p2 = x1 / n1, x2 / n2
    if abs(p1 - p2) < EFFET_MIN:
        return 0.0
    p = (x1 + x2) / (n1 + n2)
    if p <= 0 or p >= 1:
        return 0.0 if p1 == p2 else None
    return abs(p1 - p2) / math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))


def proportion_groupee(points: list[tuple[date, float, float]], per: Periodes,
                       jours_fenetre_min: int = 1) -> float | None:
    """`points` : (jour, effectif, nombre de cas). |z| fenêtre groupée vs baseline groupée, ou
    None si historique < 14 jours, Σn fenêtre < 30, Σn baseline < 50 ou moins de
    `jours_fenetre_min` dates dans la fenêtre ; 0 si la fenêtre compte moins de 5 cas (une
    poignée de cas n'est pas une campagne)."""
    if len({d for d, n, _ in points if per.fenetre(d) and n > 0}) < jours_fenetre_min:
        return None
    jours_base = {d for d, n, _ in points if per.baseline(d) and n > 0}
    n_base = sum(n for d, n, _ in points if per.baseline(d))
    x_base = sum(x for d, _, x in points if per.baseline(d))
    n_fen = sum(n for d, n, _ in points if per.fenetre(d))
    x_fen = sum(x for d, _, x in points if per.fenetre(d))
    if (len(jours_base) < HISTORIQUE_MIN_JOURS or n_base < N_BASELINE_MIN
            or n_fen < N_FENETRE_MIN):
        return None
    if round(x_fen) < OCCURRENCES_MIN:
        return 0.0
    return z_deux_proportions(x_fen, n_fen, x_base, n_base)


# --- familles -----------------------------------------------------------------------------------
# Chaque fonction renvoie la liste des scores de la fenêtre (None = non scoré). Abonnés et
# engagement renvoient None pour toute la famille si l'historique propre est insuffisant (rien
# n'est alors signalé comme anormal) ; les tests de proportions renvoient None score par score.
# Une liste sans aucun score donne la pastille « insuffisant ».

def scores_abonnes(serie: list[tuple[date, float | None]], jours_quotidiens: set[date],
                   per: Periodes, abonnes_actuels: float
                   ) -> tuple[list[float | None] | None, set[date]]:
    """La baseline (et la règle des 14 jours) ne retient que les gains mesurés sur un intervalle
    d'un jour (`jours_quotidiens`) : un gain réparti sur un trou a une variance écrasée. Les
    jours répartis de la fenêtre sont, eux, scorés."""
    base = [g for d, g in serie
            if per.baseline(d) and d in jours_quotidiens and g is not None]
    if len(base) < HISTORIQUE_MIN_JOURS:
        return None, set()
    echelle_min = max(ABONNES_ECHELLE_MIN, ABONNES_ECHELLE_RELATIVE * abonnes_actuels)
    par_jour = {d: score_robuste(g, base, echelle_min)
                for d, g in serie if per.fenetre(d) and g is not None}
    anormaux = {d for d, s in par_jour.items() if s is not None and s >= SEUIL_ORANGE}
    return list(par_jour.values()), anormaux


def _score_ratio(valeur: float, historique: list[float]) -> float | None:
    """Score d'un ratio contre les posts de la baseline (≥ 10) ; échelle minimale = 10 % de la
    médiane ; médiane nulle -> None."""
    if len(historique) < RATIO_BASELINE_MIN:
        return None
    mediane = statistics.median(historique)
    if mediane == 0:
        return None
    return score_robuste(valeur, historique, RATIO_ECHELLE_RELATIVE * abs(mediane))


def scores_engagement(posts: list[tuple[date, str, dict[str, float | None]]], per: Periodes
                      ) -> tuple[list[float | None] | None, set[str]]:
    """`posts` : (date de mesure, post_id, ratios) des posts hors réponses retenus. Pour chacun
    des 4 ratios : médiane des posts de la fenêtre (≥ 3) scorée contre les posts de la baseline.
    `posts_anormaux` (mise en évidence du graphique seulement) : posts de la fenêtre dont le
    likes/vue individuel atteint le seuil rouge."""
    if len({d for d, _, _ in posts if per.baseline(d)}) < HISTORIQUE_MIN_JOURS:
        return None, set()
    base = [r for d, _, r in posts if per.baseline(d)]
    fenetre = [(post_id, r) for d, post_id, r in posts if per.fenetre(d)]
    scores: list[float | None] = []
    for cle in ("likes_par_vue", "retweets_par_like", "reponses_par_like", "vues_par_abonne"):
        valeurs = [r[cle] for _, r in fenetre if r[cle] is not None]
        if len(valeurs) < RATIO_FENETRE_MIN:
            scores.append(None)
            continue
        scores.append(_score_ratio(statistics.median(valeurs),
                                   [r[cle] for r in base if r[cle] is not None]))
    historique_lpv = [r["likes_par_vue"] for r in base if r["likes_par_vue"] is not None]
    anormaux = set()
    for post_id, r in fenetre:
        s = None if r["likes_par_vue"] is None else _score_ratio(r["likes_par_vue"], historique_lpv)
        if s is not None and s >= SEUIL_ROUGE:
            anormaux.add(post_id)
    return scores, anormaux


def scores_reponses(lignes: list[dict], per: Periodes) -> list[float | None]:
    """`lignes` : lignes de reponses.csv du candidat avec n > 0, champ `_jour` ajouté.
    Par part : cas = Σ part × n, comparés fenêtre groupée vs baseline groupée. Moins de 2 posts
    distincts mesurés dans la fenêtre -> famille non scorée."""
    posts_fenetre = {l.get("post_id") for l in lignes if per.fenetre(l["_jour"])}
    if len(posts_fenetre) < REPONSES_POSTS_FENETRE_MIN:
        return [None] * len(PARTS_SCOREES)
    scores: list[float | None] = []
    for part in PARTS_SCOREES:
        points = []
        for ligne in lignes:
            n, valeur = nombre(ligne["n"]), nombre(ligne.get(part))
            if valeur is not None:
                points.append((ligne["_jour"], n, valeur * n))
        scores.append(proportion_groupee(points, per))
    return scores


def scores_geo(lignes_geo: list[dict], lignes_reponses: list[dict], per: Periodes
               ) -> list[float | None]:
    """(a) part étranger + fantaisiste des auteurs de réponses (geo.csv, source `reponses`) ;
    (b) part des langues autres que le français parmi les codes comptables (reponses.csv)."""
    localisation = []
    for l in lignes_geo:
        n, etr, fan = nombre(l.get("n")), nombre(l.get("etranger")), nombre(l.get("fantaisiste"))
        if l.get("source") == "reponses" and n and etr is not None and fan is not None:
            localisation.append((l["_jour"], n, etr + fan))
    langue = []
    for l in lignes_reponses:
        parts = langues(l.get("langues", ""))
        comptables = {c: p for c, p in parts.items() if langue_comptable(c)}
        n = nombre(l["n"]) * sum(comptables.values())
        if n > 0:
            non_fr = sum(p for c, p in comptables.items() if c != "fr")
            langue.append((l["_jour"], n, nombre(l["n"]) * non_fr))
    return [proportion_groupee(localisation, per, GEO_JOURS_FENETRE_MIN),
            proportion_groupee(langue, per, GEO_JOURS_FENETRE_MIN)]
