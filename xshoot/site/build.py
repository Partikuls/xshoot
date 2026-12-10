"""Génération du site statique : accueil comparatif, une fiche par compte X, méthode, mentions
légales, confidentialité, et copie des mesures publiques téléchargeables.

Les pages fonctionnent sans JavaScript (tri.js n'ajoute que le tri du tableau), n'appellent
aucune ressource externe et n'utilisent que des liens relatifs. Le texte est identique pour
tous les candidats : seuls les nombres changent. Les seuils affichés sur la page Méthode sont
lus dans le code au moment de la génération.
"""
from __future__ import annotations

import argparse
import math
import re
import shutil
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone
from importlib import resources
from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup

from xshoot import config, scoring
from xshoot import scoring_familles as familles
from xshoot.candidats import charger_candidats
from xshoot.collect import geo as collecte_geo
from xshoot.collect import reponses as collecte_reponses
from xshoot.scoring import FAMILLES, FicheCandidat, SiteData, calculer, cle_tri_anomalie
from xshoot.signals import reponses as signaux_reponses
from xshoot.site.charts import barres_gains, nuage_engagement

CHANGELOG = Path("docs/methode-changelog.md")     # relatif au dossier courant, comme les mesures
FICHIERS_STATIQUES = ("style.css", "tri.js")
ATTRIBUTION = "PARTIKULS — xshoot"

LIBELLES_PASTILLE = {"habituel": "habituel", "inhabituel": "inhabituel",
                     "tres_inhabituel": "très inhabituel", "insuffisant": "données insuffisantes",
                     "sans_objet": "—"}
NOMS_FAMILLES = {"abonnes": "Abonnés", "engagement": "Engagement", "reponses": "Qui répond",
                 "geo": "Géographie & langues"}
STATUTS = {"declare": "candidature déclarée", "pressenti": "candidature pressentie",
           "non_retenu": "candidature retirée ou non retenue"}
LIBELLES_GEO = {"france": "France", "etranger": "Étranger", "non_renseigne": "Non renseignée",
                "fantaisiste": "Fantaisiste ou illisible"}
NOMS_LANGUES = {"fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand",
                "it": "italien", "pt": "portugais", "ar": "arabe", "nl": "néerlandais",
                "ru": "russe", "uk": "ukrainien", "tr": "turc", "pl": "polonais",
                "ja": "japonais", "zh": "chinois", "ca": "catalan", "eu": "basque",
                "br": "breton", "ro": "roumain", "fa": "persan", "hi": "hindi"}
LANGUES_AFFICHEES = 5
# Liste blanche des fichiers de mesures publiés : tout autre fichier de mesures/ reste privé.
DESCRIPTIONS_DONNEES = {
    "profils.csv": "relevé quotidien des compteurs de chaque profil (abonnés, abonnements, posts)",
    "posts.csv": ("compteurs de chaque post des candidats (hors retweets), mesurés "
                  f"{scoring.AGE_POST_JOURS} jours après le jour de publication"),
    "reponses.csv": "statistiques agrégées sur les comptes qui répondent, par post",
    "geo.csv": "répartition agrégée des localisations déclarées (France, étranger…)",
    "journal.csv": "journal technique des relevés quotidiens",
}
_HANDLE = re.compile(r"[A-Za-z0-9_]{1,50}")
_URL_POST_X = re.compile(r"https://x\.com/[A-Za-z0-9_]{1,50}/status/[0-9]{1,25}")
_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
         "octobre", "novembre", "décembre"]
_MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.",
               "oct.", "nov.", "déc."]


# --- mise en forme en français ------------------------------------------------------------------

def entier_fr(n: float) -> str:
    return f"{round(n):,}".replace(",", " ")


def decimal_fr(x: float) -> str:
    """3.0 -> « 3 », 3.7 -> « 3,7 », 0.2 -> « 0,2 »."""
    return f"{x:g}".replace(".", ",")


def pourcent_fr(part: float) -> str:
    """Part (0–1) arrondie à l'unité : 0.224 -> « 22 % »."""
    return f"{round(part * 100)} %"


def taux_fr(part: float) -> str:
    """Taux de configuration sans arrondi : 0.0001 -> « 0,01 % »."""
    return f"{decimal_fr(round(part * 100, 6))} %"


def date_fr(d: date) -> str:
    jour = "1er" if d.day == 1 else str(d.day)
    return f"{jour} {_MOIS[d.month - 1]} {d.year}"


def date_courte_fr(d: date) -> str:
    return f"{d.day} {_MOIS_COURT[d.month - 1]} {d.year}"


def horodatage_fr(moment: datetime) -> str:
    utc = moment.astimezone(timezone.utc)
    return f"{date_fr(utc.date())} à {utc.hour} h {utc.minute:02d} UTC"


def _cle_nom(nom: str) -> str:
    sans_accents = unicodedata.normalize("NFD", nom)
    return "".join(c for c in sans_accents if not unicodedata.combining(c)).casefold()


# --- vues ---------------------------------------------------------------------------------------

def slug(handle: str) -> str:
    if not _HANDLE.fullmatch(handle):
        raise ValueError(f"compte X invalide : {handle!r}")
    return handle.lower()


def _pastilles(f: FicheCandidat) -> list[dict]:
    # Sans compte X, il n'y aura jamais de données : « sans objet », pas « insuffisant ».
    valeurs = {cle: ("sans_objet" if not f.candidat.handle else f.pastilles[cle]) for cle in FAMILLES}
    return [{"famille": NOMS_FAMILLES[cle], "valeur": valeurs[cle],
             "libelle": LIBELLES_PASTILLE[valeurs[cle]]} for cle in FAMILLES]


def date_premiers_indices() -> date:
    """Premier jour où une pastille peut être colorée : HISTORIQUE_MIN_JOURS jours de référence
    à partir du premier relevé complet, plus la fenêtre évaluée."""
    return config.DEBUT_COLLECTE_COMPLETE + timedelta(
        days=config.HISTORIQUE_MIN_JOURS - 1 + config.FENETRE_JOURS)


def _en_demarrage(fiches: list[FicheCandidat]) -> bool:
    """Vrai tant que moins de la moitié des comptes suivis ont au moins une pastille colorée."""
    suivis = [f for f in fiches if f.candidat.handle and f.candidat.statut != "non_retenu"]
    colores = [f for f in suivis
               if any(v not in ("insuffisant", "sans_objet") for v in f.pastilles.values())]
    return bool(suivis) and len(colores) * 2 < len(suivis)


def _anomalie(f: FicheCandidat) -> tuple[int, int, float]:
    rouges, oranges, pire = cle_tri_anomalie(f)
    return rouges, oranges, pire if math.isfinite(pire) else -1.0


def _ligne(f: FicheCandidat) -> dict:
    c = f.candidat
    rouges, oranges, pire = _anomalie(f)
    return {
        "nom": c.nom, "parti": c.parti, "statut": STATUTS.get(c.statut, ""),
        "lien": f"candidats/{slug(c.handle)}.html" if c.handle else None,
        "compte": bool(c.handle),
        "abonnes": entier_fr(f.abonnes) if f.abonnes is not None else None,
        "tri_abonnes": f.abonnes if f.abonnes is not None else -1,
        "tri_anomalie": f"{rouges},{oranges},{pire!r}",
        "pastilles": _pastilles(f),
    }


def _ordre_initial(f: FicheCandidat) -> tuple:
    rouges, oranges, pire = _anomalie(f)
    return (-rouges, -oranges, -pire, _cle_nom(f.candidat.nom))


def libelles_parts() -> dict[str, str]:
    minutes = signaux_reponses.RAFALE_S // 60
    return {
        "part_moins_30j": "Comptes créés il y a moins de 30 jours",
        "part_moins_90j": "Comptes créés il y a moins de 90 jours",
        "part_anciens": "Comptes anciens (âge non déductible de l'identifiant)",
        "part_photo_defaut": "Comptes sans photo de profil",
        "part_pseudo_genere": "Pseudos de type « nom + chiffres »",
        "part_dupliquees": "Réponses quasi identiques d'auteurs différents",
        "part_rafale_5min": f"Réponses publiées dans les {minutes} minutes suivant le post",
    }


def _points_engagement(posts: list[dict]) -> list[tuple[datetime, float, bool]]:
    points = []
    for p in posts:
        valeur = p.get("likes_par_vue")
        if valeur is None:
            continue
        try:
            quand = datetime.fromisoformat(p.get("cree_utc") or "")
        except ValueError:
            continue
        points.append((quand, valeur, bool(p.get("anormal"))))
    return points


def _posts_anormaux(posts: list[dict]) -> list[dict]:
    resultat = []
    for p in posts:
        if not p.get("anormal"):
            continue
        try:
            quand = date_courte_fr(datetime.fromisoformat(p.get("cree_utc") or "").date())
        except ValueError:
            quand = "date inconnue"
        url = p.get("url") or ""
        resultat.append({"date": quand, "url": url if _URL_POST_X.fullmatch(url) else None})
    return resultat


def _reponses(f: FicheCandidat) -> list[dict]:
    lignes = []
    for cle, libelle in libelles_parts().items():
        valeur = f.reponses_7j.get(cle)
        if valeur is None:
            continue
        reference = f.reponses_moyenne_candidats.get(cle)
        lignes.append({
            "libelle": libelle, "valeur": pourcent_fr(valeur), "largeur": _largeur(valeur),
            "reference": pourcent_fr(reference) if reference is not None else None,
            "largeur_reference": _largeur(reference) if reference is not None else None,
        })
    return lignes


def _largeur(part: float) -> float:
    """Largeur de jauge en % de la piste : la part elle-même, bornée à [0, 100]."""
    return round(min(max(part, 0.0), 1.0) * 100, 1) if math.isfinite(part) else 0.0


def _repartition(parts: dict[str, float], libelles: dict[str, str]) -> list[dict]:
    return [{"libelle": libelles[cle], "largeur": _largeur(parts[cle]),
             "texte": pourcent_fr(parts[cle])} for cle in libelles if cle in parts]


def _langues(langues: dict[str, float]) -> list[dict]:
    comptables = sorted(((p, code) for code, p in langues.items()
                         if familles.langue_comptable(code)), reverse=True)
    sans_langue = sum(p for code, p in langues.items() if not familles.langue_comptable(code))
    affichees = {NOMS_LANGUES.get(code, code): p for p, code in comptables[:LANGUES_AFFICHEES]}
    autres = sum(p for p, _ in comptables[LANGUES_AFFICHEES:])
    if autres > 0:
        affichees["autres langues"] = autres
    if sans_langue > 0:
        affichees["sans texte ou langue indéterminée"] = sans_langue
    return _repartition(affichees, {nom: nom for nom in affichees})


def _vue_fiche(f: FicheCandidat) -> dict:
    c = f.candidat
    return {
        "nom": c.nom, "parti": c.parti, "handle": c.handle, "statut": STATUTS.get(c.statut, ""),
        "url_profil": f"https://x.com/{c.handle}",
        "abonnes": entier_fr(f.abonnes) if f.abonnes is not None else None,
        "pastilles": {cle: p for cle, p in zip(FAMILLES, _pastilles(f))},
        "svg_gains": Markup(barres_gains(f.serie_gains, f.jours_anormaux, f.evenements)),
        "evenements": [{"date": date_courte_fr(d), "libelle": libelle}
                       for d, libelle in f.evenements],
        "svg_engagement": Markup(nuage_engagement(_points_engagement(f.posts))),
        "posts_anormaux": _posts_anormaux(f.posts),
        "reponses": _reponses(f),
        "geo": _repartition(f.geo_7j, LIBELLES_GEO),
        "langues": _langues(f.langues_7j),
    }


def frequence_hasard() -> str:
    """Fréquence attendue, par le seul hasard, d'une semaine « inhabituel » pour les abonnés.
    L'estimation ne vaut que pour un seuil orange de 3 sur une fenêtre de 7 jours : tout
    changement de ces paramètres doit faire réviser ce texte, d'où l'erreur à la génération."""
    if config.SEUIL_ORANGE != 3 or config.FENETRE_JOURS != 7:
        raise ValueError("Méthode : « environ une semaine sur 20 » suppose SEUIL_ORANGE = 3 et "
                         "FENETRE_JOURS = 7 ; réviser cette estimation avant de publier.")
    return "environ une semaine sur 20"


def contexte_methode() -> dict:
    """Seuils et planchers, lus dans le code au moment de la génération."""
    rafale_s = signaux_reponses.RAFALE_S
    return {
        "fenetre": config.FENETRE_JOURS, "baseline": config.BASELINE_JOURS,
        "historique_min": config.HISTORIQUE_MIN_JOURS,
        "seuil_orange": decimal_fr(config.SEUIL_ORANGE),
        "seuil_rouge": decimal_fr(config.SEUIL_ROUGE),
        "points_min": familles.HISTORIQUE_MIN_POINTS,
        "abonnes_echelle_min": decimal_fr(familles.ABONNES_ECHELLE_MIN),
        "abonnes_echelle_relative": taux_fr(familles.ABONNES_ECHELLE_RELATIVE),
        "serie_jours": scoring.SERIE_JOURS,
        "age_post": scoring.AGE_POST_JOURS,
        "ratio_fenetre_min": familles.RATIO_FENETRE_MIN,
        "ratio_baseline_min": familles.RATIO_BASELINE_MIN,
        "ratio_echelle_relative": taux_fr(familles.RATIO_ECHELLE_RELATIVE),
        "likes_min": entier_fr(scoring.LIKES_MIN), "vues_min": entier_fr(scoring.VUES_MIN),
        "likes_par_vue_max": decimal_fr(scoring.LIKES_PAR_VUE_MAX),
        "posts_reponses": collecte_reponses.POSTS_PAR_CANDIDAT,
        "pages_reponses": collecte_reponses.MAX_PAGES,
        "reponses_min": collecte_reponses.REPONSES_MIN,
        "profils_min": collecte_geo.PROFILS_MIN,
        "reponses_posts_min": familles.REPONSES_POSTS_FENETRE_MIN,
        "geo_jours_min": familles.GEO_JOURS_FENETRE_MIN,
        "n_fenetre_min": familles.N_FENETRE_MIN, "n_baseline_min": familles.N_BASELINE_MIN,
        "effet_min_points": decimal_fr(round(familles.EFFET_MIN * 100, 6)),
        "occurrences_min": familles.OCCURRENCES_MIN,
        "rafale": f"{rafale_s // 60} minutes" if rafale_s % 60 == 0 else f"{rafale_s} secondes",
        "jaccard": decimal_fr(signaux_reponses.SEUIL_JACCARD),
        "mots_min_doublon": signaux_reponses.MOTS_MIN_DOUBLON,
        "chiffres_pseudo": signaux_reponses.CHIFFRES_PSEUDO_GENERE,
        "limite_abonnes": collecte_geo.LIMITE_ABONNES,
        "debut_collecte": date_fr(config.DEBUT_COLLECTE),
        "frequence_hasard": frequence_hasard(),
    }


def lire_changelog(chemin: Path) -> list[str]:
    """Entrées « - … » du journal des changements de méthode (texte brut, échappé au rendu)."""
    return [ligne[2:].strip() for ligne in Path(chemin).read_text(encoding="utf-8").splitlines()
            if ligne.startswith("- ")]


# --- écriture -----------------------------------------------------------------------------------

def _environnement() -> Environment:
    return Environment(loader=PackageLoader("xshoot.site", "templates"), autoescape=True,
                       undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
                       keep_trailing_newline=True)


def _ecrire(env: Environment, gabarit: str, chemin: Path, **contexte) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(env.get_template(gabarit).render(**contexte), encoding="utf-8")


def _copier_statiques(sortie: Path) -> None:
    statiques = resources.files("xshoot.site").joinpath("static")
    for nom in FICHIERS_STATIQUES:
        (sortie / nom).write_bytes(statiques.joinpath(nom).read_bytes())


def _licence() -> str:
    return (f"Données publiées par {config.EDITEUR.upper()} sous licence {config.LICENCE} "
            "(Creative Commons Attribution 4.0 International).\n"
            "https://creativecommons.org/licenses/by/4.0/deed.fr\n\n"
            f"Attribution demandée : « {ATTRIBUTION} ».\n\n"
            "Ces fichiers ne contiennent que des agrégats : aucune donnée individuelle "
            "d'utilisateur de X.\n"
            "Ajout seul : une ligne publiée n'est jamais modifiée ni supprimée.\n")


def _copier_donnees(mesures_dir: Path, destination: Path) -> list[dict]:
    destination.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for nom, description in DESCRIPTIONS_DONNEES.items():     # liste blanche, rien d'autre
        source = Path(mesures_dir) / nom
        if source.is_file():
            shutil.copyfile(source, destination / nom)
            fichiers.append({"nom": nom, "description": description})
    (destination / "LICENCE.txt").write_text(_licence(), encoding="utf-8")
    return fichiers


def construire_site(data: SiteData, sortie: Path, mesures_dir: Path,
                    changelog: Path = CHANGELOG) -> None:
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    env = _environnement()
    fichiers = _copier_donnees(mesures_dir, sortie / "donnees")
    commun = {"maj": horodatage_fr(data.genere_le), "version": data.methode_version,
              "licence": config.LICENCE, "editeur": config.EDITEUR,
              "directeur_publication": config.DIRECTEUR_PUBLICATION,
              "contact": config.CONTACT_EMAIL, "fenetre": config.FENETRE_JOURS,
              "historique_min": config.HISTORIQUE_MIN_JOURS}

    retenues = sorted((f for f in data.fiches if f.candidat.statut != "non_retenu"),
                      key=_ordre_initial)
    retirees = sorted((f for f in data.fiches if f.candidat.statut == "non_retenu"),
                      key=lambda f: _cle_nom(f.candidat.nom))
    _ecrire(env, "index.html", sortie / "index.html", racine="", **commun,
            lignes=[_ligne(f) for f in retenues], retirees=[_ligne(f) for f in retirees],
            demarrage=_en_demarrage(data.fiches),
            debut_collecte=date_fr(config.DEBUT_COLLECTE_COMPLETE),
            premiers_indices=date_fr(date_premiers_indices()))
    for f in data.fiches:
        if f.candidat.handle:
            _ecrire(env, "candidat.html", sortie / "candidats" / f"{slug(f.candidat.handle)}.html",
                    racine="../", **commun, fiche=_vue_fiche(f))
    _ecrire(env, "methode.html", sortie / "methode.html", racine="", **commun,
            m=contexte_methode(), parts=libelles_parts(), libelles=LIBELLES_PASTILLE,
            changelog=lire_changelog(changelog), fichiers=fichiers, attribution=ATTRIBUTION)
    _ecrire(env, "mentions.html", sortie / "mentions.html", racine="", **commun)
    _ecrire(env, "confidentialite.html", sortie / "confidentialite.html", racine="", **commun,
            suppression=date_fr(config.SUPPRESSION_DONNEES_BRUTES))
    _copier_statiques(sortie)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m xshoot.site.build")
    parser.add_argument("--sortie", type=Path, required=True, help="dossier du site généré")
    args = parser.parse_args(argv)
    aujourd_hui = datetime.now(timezone.utc).date()
    data = calculer(config.MESURES_DIR, charger_candidats(Path("candidats.csv")),
                    Path("evenements.csv"), aujourd_hui)
    construire_site(data, args.sortie, config.MESURES_DIR)
    print(f"Site généré dans {args.sortie} ({len(data.fiches)} candidats)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
