import itertools
import math
import random
from datetime import date, timedelta

from xshoot import METHODE_VERSION
from xshoot.candidats import Candidat
from xshoot.collect.posts import COLONNES as COL_POSTS
from xshoot.collect.profils import COLONNES as COL_PROFILS
from xshoot.collect.reponses import COLONNES as COL_REPONSES
from xshoot.collect.geo import COLONNES as COL_GEO
from xshoot.scoring import (
    FicheCandidat, SiteData, calculer, cle_tri_anomalie, gains_journaliers, pastille,
    ratios_post, score_robuste,
)
from xshoot.store import append_rows

AUJ = date(2026, 12, 9)          # fenêtre 2026-12-03..09, baseline 2026-11-03..12-02
PARTS = ["part_moins_30j", "part_moins_90j", "part_anciens", "part_photo_defaut",
         "part_pseudo_genere", "part_dupliquees", "part_rafale_5min"]


def j(k: int) -> date:
    """Le jour AUJ - k."""
    return AUJ - timedelta(days=k)


def candidat(handle="cand", statut="declare", nom=None):
    return Candidat(nom=nom or handle, parti="P", statut=statut, handle=handle, user_id="",
                    source_handle="s", handle_verifie="oui", actif=True)


def profils(mesures, handle, releves):
    append_rows(mesures / "profils.csv", COL_PROFILS,
                [{"date": d.isoformat(), "handle": handle, "abonnes": str(a)} for d, a in releves])


def post(mesures, handle, d, post_id, likes, vues, retweets=10, reponses=5, abonnes=10000,
         est_reponse="False", age=2):
    append_rows(mesures / "posts.csv", COL_POSTS, [{
        "date_mesure": d.isoformat(), "handle": handle, "post_id": post_id,
        "cree_utc": f"{(d - timedelta(days=age)).isoformat()}T12:00:00+00:00",
        "est_reponse": est_reponse, "likes": str(likes), "retweets": str(retweets),
        "reponses": str(reponses), "vues": str(vues), "abonnes_auteur": str(abonnes),
        "url": f"https://x.com/{handle}/status/{post_id}"}])


_IDS = itertools.count()


def reponse(mesures, handle, d, n, langues="fr:1.0", post_id=None, **parts):
    """Une ligne de reponses.csv ; chaque ligne porte un post distinct sauf `post_id` imposé."""
    ligne = {"date_mesure": d.isoformat(), "handle": handle,
             "post_id": post_id or f"p{next(_IDS)}", "n": str(n), "langues": langues}
    ligne.update({p: str(parts.get(p, 0.0)) for p in PARTS})
    append_rows(mesures / "reponses.csv", COL_REPONSES, [ligne])


def geo(mesures, handle, d, n, france, etranger, non_renseigne, fantaisiste, source="reponses"):
    append_rows(mesures / "geo.csv", COL_GEO, [{
        "date_mesure": d.isoformat(), "handle": handle, "source": source, "n": str(n),
        "france": str(france), "etranger": str(etranger), "non_renseigne": str(non_renseigne),
        "fantaisiste": str(fantaisiste)}])


def reponses_fenetre(mesures, handle, n_total, **kw):
    """Fenêtre de réponses : deux posts, sur deux dates (J-1, J-2), n_total / 2 chacun."""
    for k in (1, 2):
        reponse(mesures, handle, j(k), n_total / 2, **kw)


def geo_fenetre(mesures, handle, *lignes):
    """Fenêtre géo : une ligne (n, france, etranger, non_renseigne, fantaisiste) par date."""
    for k, valeurs in enumerate(lignes, start=1):
        geo(mesures, handle, j(k), *valeurs)


def run(tmp_path, candidats, evenements=""):
    ev = tmp_path / "evenements.csv"
    ev.write_text("date,handle,libelle\n" + evenements, encoding="utf-8")
    return calculer(tmp_path / "mesures", candidats, ev, AUJ)


def fiche(data: SiteData, handle: str) -> FicheCandidat:
    return next(f for f in data.fiches if f.candidat.handle == handle)


# --- fonctions pures ---------------------------------------------------------------------------

def test_score_robuste():
    assert score_robuste(10, [10] * 20) == 0.0
    assert score_robuste(10, [1, 2, 3]) is None
    assert score_robuste(100, [10, 11, 9, 10, 12, 8, 10, 11, 9, 10]) > 5


def test_score_robuste_mad_nul_et_constante():
    # MAD nul (8 zéros sur 10) -> 1,2533 × écart absolu moyen à la médiane (0,2)
    assert math.isclose(score_robuste(1, [0] * 8 + [1] * 2), 1 / (1.2533 * 0.2))


def test_score_robuste_jamais_infini():
    assert score_robuste(1, [0] * 10) is None            # échelle nulle : on ne conclut pas
    assert score_robuste(0, [0] * 10) == 0.0
    assert score_robuste(10, [0] * 10, echelle_min=5) == 2.0
    # l'échelle minimale ne joue que si elle dépasse l'échelle robuste
    assert score_robuste(100, [10, 11, 9, 10, 12, 8, 10, 11, 9, 10], echelle_min=0.5) > 5
    assert score_robuste(-5, [0, 1, 2, 3, 4, 5, 6]) == score_robuste(11, [0, 1, 2, 3, 4, 5, 6])


def test_pastille():
    assert pastille([None, None]) == "insuffisant"
    assert pastille([1.0, 3.2]) == "inhabituel"
    assert pastille([5.0]) == "tres_inhabituel"
    assert pastille([]) == "insuffisant"
    assert pastille([None, 2.9]) == "habituel"
    assert pastille([float("inf")]) == "tres_inhabituel"


def test_trou_reparti_pas_de_pic():          # Review Focus 1
    lignes = [{"date": "2026-12-01", "abonnes": "1000"}, {"date": "2026-12-04", "abonnes": "1300"}]
    assert gains_journaliers(lignes) == [(date(2026, 12, 2), 100.0), (date(2026, 12, 3), 100.0),
                                         (date(2026, 12, 4), 100.0)]


def test_gains_ordre_quelconque_et_releve_unique():
    lignes = [{"date": "2026-12-03", "abonnes": "1100"}, {"date": "2026-12-02", "abonnes": "1000"},
              {"date": "2026-12-04", "abonnes": "1050"}]
    assert gains_journaliers(lignes) == [(date(2026, 12, 3), 100.0), (date(2026, 12, 4), -50.0)]
    assert gains_journaliers(lignes[:1]) == []
    assert gains_journaliers([]) == []


def test_ratios_sans_division_par_zero():    # Review Focus 2
    r = ratios_post({"likes": "0", "retweets": "3", "reponses": "1", "vues": "", "abonnes_auteur": "0"})
    assert r["likes_par_vue"] is None and r["retweets_par_like"] is None and r["vues_par_abonne"] is None


def test_ratios_vues_incoherentes():           # vues < likes : donnée impossible
    r = ratios_post({"likes": "305", "retweets": "40", "reponses": "12", "vues": "7",
                     "abonnes_auteur": "50000"})
    assert r["likes_par_vue"] is None and r["vues_par_abonne"] is None
    assert math.isclose(r["retweets_par_like"], 40 / 305)


def test_ratios_vues_implausibles():             # likes/vue > 0,2 : artefact du fournisseur
    r = ratios_post({"likes": "172", "retweets": "30", "reponses": "10", "vues": "646",
                     "abonnes_auteur": "50000"})
    assert r["likes_par_vue"] is None and r["vues_par_abonne"] is None
    assert math.isclose(r["retweets_par_like"], 30 / 172)
    r = ratios_post({"likes": "100", "retweets": "5", "reponses": "2", "vues": "500",
                     "abonnes_auteur": "1000"})                 # exactement 0,2 : plausible
    assert r["likes_par_vue"] == 0.2 and r["vues_par_abonne"] == 0.5


def test_ratios_denominateurs_minimaux():
    r = ratios_post({"likes": "19", "retweets": "5", "reponses": "2", "vues": "499",
                     "abonnes_auteur": "1000"})
    assert r["likes_par_vue"] is None                       # vues < 500
    assert r["retweets_par_like"] is None and r["reponses_par_like"] is None   # likes < 20
    assert math.isclose(r["vues_par_abonne"], 0.499)
    r = ratios_post({"likes": "20", "retweets": "5", "reponses": "2", "vues": "500",
                     "abonnes_auteur": "1000"})
    assert r["likes_par_vue"] == 0.04 and r["retweets_par_like"] == 0.25


def test_ratios_valeurs():
    r = ratios_post({"likes": "50", "retweets": "10", "reponses": "5", "vues": "1000",
                     "abonnes_auteur": "2000"})
    assert r == {"likes_par_vue": 0.05, "retweets_par_like": 0.2, "reponses_par_like": 0.1,
                 "vues_par_abonne": 0.5}


# --- calculer : garde-fous ---------------------------------------------------------------------

def test_petit_compte_insuffisant(tmp_path): # Review Focus 3
    m = tmp_path / "mesures"
    # 20 jours de profils (J-23..J-3) : 16 jours de gains dans la baseline, 4 dans la fenêtre
    profils(m, "petit", [(j(k), 1000 + 100 * (23 - k)) for k in range(23, 2, -1)])
    # 3 posts au total
    post(m, "petit", j(20), "a", 10, 1000)
    post(m, "petit", j(15), "b", 12, 1000)
    post(m, "petit", j(1), "c", 500, 1000)
    # 2 lignes de réponses (n=8 chacune)
    reponse(m, "petit", j(20), 8, part_moins_30j=0.0)
    reponse(m, "petit", j(1), 8, part_moins_30j=1.0)
    f = fiche(run(tmp_path, [candidat("petit")]), "petit")
    assert f.pastilles["engagement"] == "insuffisant"
    assert f.pastilles["reponses"] == "insuffisant"
    assert f.pastilles["geo"] == "insuffisant"
    assert f.pastilles["abonnes"] != "insuffisant"
    assert f.score_max["engagement"] is None and f.score_max["reponses"] is None
    assert f.posts_anormaux == set()


def test_historique_trop_court_insuffisant_meme_avec_pic(tmp_path):
    m = tmp_path / "mesures"
    # 10 jours de baseline seulement (< 14), avec assez de posts et de réponses
    for k in range(7, 17):
        post(m, "court", j(k), f"b{k}", 30 + k % 3, 1000)
        reponse(m, "court", j(k), 30, part_moins_30j=0.05)
    post(m, "court", j(1), "pic", 900, 1000)
    reponse(m, "court", j(1), 30, part_moins_30j=0.9)
    profils(m, "court", [(j(k), 1000 + 100 * (20 - k)) for k in range(20, 0, -1)] + [(AUJ, 99999)])
    f = fiche(run(tmp_path, [candidat("court")]), "court")
    assert f.pastilles == {"abonnes": "insuffisant", "engagement": "insuffisant",
                           "reponses": "insuffisant", "geo": "insuffisant"}
    assert f.jours_anormaux == set() and f.posts_anormaux == set()


def test_reponses_baseline_moins_de_20_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 37):                       # 30 jours, mais n=0 ou 1 -> somme n = 15 < 50
        reponse(m, "rare", j(k), 1 if k % 2 else 0, part_moins_30j=0.0)
    reponses_fenetre(m, "rare", 40, part_moins_30j=1.0)
    f = fiche(run(tmp_path, [candidat("rare")]), "rare")
    assert f.pastilles["reponses"] == "insuffisant"


def test_lignes_reponses_n_zero_ignorees(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 17):                       # 10 jours réels
        reponse(m, "trous", j(k), 20, part_moins_30j=0.05 + 0.01 * (k % 3))
    for k in range(17, 37):                      # 20 jours de « trous » (n=0)
        reponse(m, "trous", j(k), 0)
    reponse(m, "trous", j(1), 40, part_moins_30j=0.06)
    reponse(m, "trous", j(2), 0)
    f = fiche(run(tmp_path, [candidat("trous")]), "trous")
    assert f.pastilles["reponses"] == "insuffisant"       # les trous ne comptent pas comme historique
    assert math.isclose(f.reponses_7j["part_moins_30j"], 0.06)   # la ligne n=0 ne dilue pas la moyenne


def test_candidat_sans_handle(tmp_path):
    sans = candidat("")
    data = run(tmp_path, [sans])
    f = data.fiches[0]
    assert f.abonnes is None
    assert set(f.pastilles.values()) == {"sans_objet"}   # jamais de données : pas « insuffisant »
    assert set(f.pastilles) == {"abonnes", "engagement", "reponses", "geo"}
    assert f.serie_gains == [] and f.posts == [] and f.reponses_7j == {} and f.geo_7j == {}


# --- calculer : détection ----------------------------------------------------------------------

def test_pic_abonnes_detecte(tmp_path):
    m = tmp_path / "mesures"
    releves = [(j(k), 10000 + 100 * (41 - k)) for k in range(41, 0, -1)]   # +100/jour
    releves.append((AUJ, releves[-1][1] + 2000))                            # pic dans la fenêtre
    profils(m, "pic", releves)
    f = fiche(run(tmp_path, [candidat("pic")]), "pic")
    assert f.pastilles["abonnes"] == "tres_inhabituel"
    assert AUJ in f.jours_anormaux and j(1) not in f.jours_anormaux
    assert f.abonnes == releves[-1][1]
    assert f.serie_gains[-1] == (AUJ, 2000.0)
    assert len(f.serie_gains) == 41 and f.serie_gains[0][0] == j(40)


def test_trou_dans_la_fenetre_pas_de_pic(tmp_path):  # Review Focus 1, de bout en bout
    m = tmp_path / "mesures"
    releves = [(j(k), 10000 + 100 * (41 - k)) for k in range(41, -1, -1) if k not in (2, 3, 4)]
    profils(m, "trou", releves)
    f = fiche(run(tmp_path, [candidat("trou")]), "trou")
    assert f.pastilles["abonnes"] == "habituel"
    assert f.jours_anormaux == set()


def test_serie_limitee_a_60_jours(tmp_path):
    m = tmp_path / "mesures"
    profils(m, "long", [(j(k), 1000 + k % 3) for k in range(90, -1, -1)])
    f = fiche(run(tmp_path, [candidat("long")]), "long")
    assert len(f.serie_gains) == 60 and f.serie_gains[0][0] == j(59)


def test_pic_engagement_detecte(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 37):
        post(m, "eng", j(k), f"b{k}", 30 + k % 5, 1000, retweets=5 + k % 3, reponses=2 + k % 2)
    post(m, "eng", j(3), "normal", 32, 1000, retweets=6, reponses=2)
    post(m, "eng", j(3), "orange", 44, 1000, retweets=8, reponses=3)   # score individuel ~3,75
    for i in range(3):                                       # médiane de la fenêtre : likes/vue ×3
        post(m, "eng", j(1 + i % 2), f"gonfle{i}", 96, 1000, retweets=18, reponses=6)
    post(m, "eng", j(1), "reponse", 999, 1000, est_reponse="True")    # réponse : exclue
    post(m, "eng", j(1), "inconnu", 999, 1000, est_reponse="")        # statut inconnu : exclu
    f = fiche(run(tmp_path, [candidat("eng")]), "eng")
    assert f.pastilles["engagement"] == "tres_inhabituel"
    assert f.posts_anormaux == {"gonfle0", "gonfle1", "gonfle2"}
    ids = {p["post_id"]: p for p in f.posts}
    assert "reponse" not in ids and "inconnu" not in ids and len(ids) == 35     # « orange » : < seuil rouge, non surligné
    assert ids["gonfle0"]["anormal"] is True and ids["normal"]["anormal"] is False
    assert math.isclose(ids["gonfle0"]["likes_par_vue"], 0.096)
    assert ids["gonfle0"]["url"].endswith("/gonfle0") and ids["gonfle0"]["cree_utc"]


def test_pic_reponses_detecte(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "rep", j(k), 25, part_moins_30j=(0.04, 0.05, 0.06)[k % 3],
                part_moins_90j=0.1, part_anciens=0.2)
    reponses_fenetre(m, "rep", 40, part_moins_30j=0.6, part_moins_90j=0.1, part_anciens=0.2)
    f = fiche(run(tmp_path, [candidat("rep")]), "rep")
    assert f.pastilles["reponses"] == "tres_inhabituel"
    assert f.score_max["reponses"] >= 5
    assert set(f.reponses_7j) == set(PARTS)
    assert math.isclose(f.reponses_7j["part_moins_30j"], 0.6)


def test_reponses_habituelles(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "calme", j(k), 25, part_moins_30j=(0.04, 0.05, 0.06)[k % 3])
    reponses_fenetre(m, "calme", 40, part_moins_30j=0.07)   # écart < 5 points
    f = fiche(run(tmp_path, [candidat("calme")]), "calme")
    assert f.pastilles["reponses"] == "habituel"


def test_geo_pic_etranger_detecte(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        geo(m, "geo", j(k), 10, 5, 1, 4, 0)
    geo_fenetre(m, "geo", (20, 3, 12, 2, 3), (20, 2, 13, 3, 2))
    f = fiche(run(tmp_path, [candidat("geo")]), "geo")
    assert f.pastilles["geo"] == "tres_inhabituel"
    assert f.geo_7j == {"france": 0.125, "etranger": 0.625, "non_renseigne": 0.125,
                        "fantaisiste": 0.125}


def test_geo_petit_echantillon_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        geo(m, "geo", j(k), 10, 5, 1, 4, 0)
    geo_fenetre(m, "geo", (3, 0, 3, 0, 0), (4, 0, 4, 0, 0))  # n=7 < 30 dans la fenêtre
    f = fiche(run(tmp_path, [candidat("geo")]), "geo")
    assert f.pastilles["geo"] == "insuffisant"


def test_geo_repli_sur_abonnes_pour_l_affichage(tmp_path):
    m = tmp_path / "mesures"
    geo(m, "ab", j(1), 200, 100, 20, 60, 20, source="abonnes")
    f = fiche(run(tmp_path, [candidat("ab")]), "ab")
    assert f.geo_7j == {"france": 0.5, "etranger": 0.1, "non_renseigne": 0.3, "fantaisiste": 0.1}
    assert f.pastilles["geo"] == "insuffisant"


def test_langues_pseudo_codes_exclus(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "qme", j(k), 20, langues="fr:0.9;qme:0.1")
        reponse(m, "en", j(k), 20, langues="fr:0.9;qme:0.1")
    # fenêtre : 40 % de pseudo-codes / und / zxx -> la part non française reste nulle
    reponses_fenetre(m, "qme", 100, langues="fr:0.6;qme:0.2;qht:0.1;und:0.05;zxx:0.05")
    # fenêtre : 40 % d'anglais -> vraie hausse
    reponses_fenetre(m, "en", 40, langues="fr:0.6;en:0.4")
    data = run(tmp_path, [candidat("qme"), candidat("en")])
    assert fiche(data, "qme").pastilles["geo"] == "habituel"
    assert fiche(data, "en").pastilles["geo"] == "tres_inhabituel"
    assert math.isclose(fiche(data, "qme").langues_7j["qme"], 0.2)   # affichage : tous les codes


# --- contexte et tri ---------------------------------------------------------------------------

def test_non_retenu_exclu_de_la_moyenne(tmp_path):
    m = tmp_path / "mesures"
    reponse(m, "a", j(1), 10, part_moins_30j=0.1)
    reponse(m, "b", j(2), 30, part_moins_30j=0.3)
    reponse(m, "b", j(3), 10, part_moins_30j=0.7)      # moyenne pondérée de b : 0.4
    reponse(m, "c", j(1), 10, part_moins_30j=0.9)      # non retenu
    data = run(tmp_path, [candidat("a"), candidat("b", statut="pressenti"),
                          candidat("c", statut="non_retenu"), candidat("vide"), candidat("")])
    assert math.isclose(fiche(data, "b").reponses_7j["part_moins_30j"], 0.4)
    for f in data.fiches:
        assert math.isclose(f.reponses_moyenne_candidats["part_moins_30j"], 0.25)
        assert set(f.reponses_moyenne_candidats) == set(PARTS)


def test_evenements_et_metadonnees(tmp_path):
    m = tmp_path / "mesures"
    profils(m, "a", [(j(1), 100), (AUJ, 110)])
    data = run(tmp_path, [candidat("a"), candidat("b")],
               evenements=f"{j(3).isoformat()},,Débat\n{j(2).isoformat()},a,Passage télé\n"
                          f"{j(1).isoformat()},b,Meeting\n")
    assert fiche(data, "a").evenements == [(j(3), "Débat"), (j(2), "Passage télé")]
    assert fiche(data, "b").evenements == [(j(3), "Débat"), (j(1), "Meeting")]
    assert fiche(data, "a").abonnes == 110 and fiche(data, "b").abonnes is None
    assert data.methode_version == METHODE_VERSION
    assert data.genere_le.tzinfo is not None


def test_cle_tri_anomalie():
    def f(pastilles, scores):
        return FicheCandidat(candidat=candidat(), abonnes=None, pastilles=pastilles,
                             score_max=scores, serie_gains=[], jours_anormaux=set(), posts=[],
                             posts_anormaux=set(), reponses_7j={}, reponses_moyenne_candidats={},
                             geo_7j={}, langues_7j={}, evenements=[])
    rouge = f({"abonnes": "tres_inhabituel", "geo": "habituel"}, {"abonnes": 6.0, "geo": 1.0})
    deux_orange = f({"abonnes": "inhabituel", "geo": "inhabituel"}, {"abonnes": 4.0, "geo": 3.5})
    orange_fort = f({"abonnes": "inhabituel", "geo": "insuffisant"}, {"abonnes": 4.9, "geo": None})
    orange_faible = f({"abonnes": "inhabituel", "geo": "habituel"}, {"abonnes": 3.1, "geo": 0.0})
    rien = f({"abonnes": "insuffisant"}, {"abonnes": None})
    assert cle_tri_anomalie(rouge) == (1, 0, 6.0)
    ordre = sorted([rien, orange_faible, rouge, orange_fort, deux_orange],
                   key=cle_tri_anomalie, reverse=True)
    assert ordre == [rouge, deux_orange, orange_fort, orange_faible, rien]


def test_reponses_fenetre_minuscule_insuffisante(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "mini", j(k), 25, part_moins_30j=0.0)
    reponses_fenetre(m, "mini", 2, part_moins_30j=1.0)       # 2 réponses dans la fenêtre
    f = fiche(run(tmp_path, [candidat("mini")]), "mini")
    assert f.pastilles["reponses"] == "insuffisant"


def test_deux_doublons_sur_baseline_nulle_pas_tres_inhabituel(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "dup", j(k), 15, part_dupliquees=0.0)     # baseline : 300 réponses, 0 doublon
    reponses_fenetre(m, "dup", 20, part_dupliquees=0.1)      # fenêtre : 2 doublons sur 20
    f = fiche(run(tmp_path, [candidat("dup")]), "dup")
    assert f.pastilles["reponses"] != "tres_inhabituel"


def test_petit_compte_abonnes_plus_un_habituel(tmp_path):
    m = tmp_path / "mesures"
    # gains de 0, avec un +1 tous les 10 jours (MAD nul, écart moyen minuscule), puis +2
    releves = [(j(k), 40 + (41 - k) // 10) for k in range(41, 0, -1)]
    releves.append((AUJ, releves[-1][1] + 2))
    profils(m, "mini", releves)
    f = fiche(run(tmp_path, [candidat("mini")]), "mini")
    assert f.pastilles["abonnes"] == "habituel"
    assert f.jours_anormaux == set()


def test_ratio_a_mediane_nulle_non_score(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 37):                                   # presque aucune réponse : médiane 0
        post(m, "zero", j(k), f"b{k}", 30 + k % 5, 1000, retweets=5 + k % 3,
             reponses=1 if k % 10 == 0 else 0)
    for i in range(3):
        post(m, "zero", j(1 + i), f"w{i}", 31 + i, 1000, retweets=6, reponses=20)
    f = fiche(run(tmp_path, [candidat("zero")]), "zero")
    assert f.pastilles["engagement"] == "habituel" and f.posts_anormaux == set()


def test_ratio_constant_echelle_minimale(tmp_path):
    m = tmp_path / "mesures"
    for h in ("cst", "dbl"):
        for k in range(7, 37):                               # ratios exactement constants
            post(m, h, j(k), f"{h}b{k}", 30, 1000, retweets=6, reponses=3)
    for i in range(3):
        post(m, "cst", j(1 + i), f"bruit{i}", 31, 1000, retweets=6, reponses=3)   # +3 %
        post(m, "dbl", j(1 + i), f"double{i}", 60, 1000, retweets=12, reponses=6)  # ×2
    data = run(tmp_path, [candidat("cst"), candidat("dbl")])
    cst, dbl = fiche(data, "cst"), fiche(data, "dbl")
    assert cst.pastilles["engagement"] == "habituel" and cst.posts_anormaux == set()
    assert dbl.pastilles["engagement"] == "tres_inhabituel"
    assert dbl.posts_anormaux == {"double0", "double1", "double2"}


def test_aucun_score_infini_sur_baselines_nulles(tmp_path):
    m = tmp_path / "mesures"
    profils(m, "nul", [(j(k), 500) for k in range(41, 0, -1)] + [(AUJ, 900)])
    for k in range(7, 37):
        post(m, "nul", j(k), f"b{k}", 30, 1000, retweets=0, reponses=0, abonnes=10000)
        reponse(m, "nul", j(k), 10, langues="fr:1.0")        # toutes les parts à 0
        geo(m, "nul", j(k), 10, 10, 0, 0, 0)                 # 0 étranger
    for i in range(3):
        post(m, "nul", j(1 + i), f"w{i}", 90, 1000, retweets=40, reponses=40, abonnes=10000)
    reponses_fenetre(m, "nul", 40, langues="fr:0.5;en:0.5", **{p: 0.5 for p in PARTS})
    geo_fenetre(m, "nul", (20, 0, 20, 0, 0), (20, 0, 20, 0, 0))
    data = run(tmp_path, [candidat("nul")])
    f = fiche(data, "nul")
    assert all(s is None or math.isfinite(s) for s in f.score_max.values())
    assert all(math.isfinite(v) for v in cle_tri_anomalie(f))
    # les écarts francs restent détectés, avec des scores finis
    assert f.pastilles == {"abonnes": "tres_inhabituel", "engagement": "tres_inhabituel",
                           "reponses": "tres_inhabituel", "geo": "tres_inhabituel"}


def test_ecart_de_moins_de_5_points_jamais_colore(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 27):
        reponse(m, "gros", j(k), 100, part_moins_30j=0.05)   # baseline : 2 000 réponses
    for k in range(0, 7):
        reponse(m, "gros", j(k), 150, part_moins_30j=0.08)   # fenêtre : 1 050 réponses, +3 points
    f = fiche(run(tmp_path, [candidat("gros")]), "gros")
    assert f.pastilles["reponses"] == "habituel" and f.score_max["reponses"] == 0.0


def test_plancher_d_occurrences(tmp_path):
    m = tmp_path / "mesures"
    for h in ("deux", "huit"):
        for k in range(7, 27):
            reponse(m, h, j(k), 15, part_dupliquees=0.0)     # baseline : 0 doublon sur 300
    reponse(m, "deux", j(1), 17, part_dupliquees=1 / 17)     # 2 doublons sur 35 : < 5 cas
    reponse(m, "deux", j(2), 18, part_dupliquees=1 / 18)
    reponses_fenetre(m, "huit", 40, part_dupliquees=8 / 40)  # 8 doublons sur 40
    data = run(tmp_path, [candidat("deux"), candidat("huit")])
    assert fiche(data, "deux").pastilles["reponses"] == "habituel"
    assert fiche(data, "huit").pastilles["reponses"] in ("inhabituel", "tres_inhabituel")


# --- revue, ronde 1 : engagement par médiane, baseline sans jours interpolés, planchers -------

def posts_aleatoires(m, handle, rng, jours, par_jour, facteur_likes=1.0, prefixe="b"):
    """Engagement réaliste à queue lourde (log-normales) ; `facteur_likes` multiplie likes/vue."""
    for k in jours:
        for i in range(par_jour):
            vues = int(rng.lognormvariate(math.log(20000), 0.8))
            likes = min(vues, round(vues * rng.lognormvariate(math.log(0.02), 0.5) * facteur_likes))
            post(m, handle, j(k), f"{prefixe}{k}_{i}", likes, vues,
                 retweets=round(likes * rng.lognormvariate(math.log(0.2), 0.5)),
                 reponses=round(likes * rng.lognormvariate(math.log(0.08), 0.7)), abonnes=100000)


SEED = 0   # 200 graines : même loi -> habituel 200/200 ; likes/vue ×3 -> signalé 145/200


def test_engagement_meme_loi_que_la_baseline_habituel(tmp_path):
    m = tmp_path / "mesures"
    rng = random.Random(SEED)
    posts_aleatoires(m, "meme", rng, range(7, 37), 2)
    posts_aleatoires(m, "meme", rng, range(0, 7), 2, prefixe="w")
    f = fiche(run(tmp_path, [candidat("meme")]), "meme")
    assert f.pastilles["engagement"] == "habituel"


def test_engagement_mediane_triplee_signalee(tmp_path):
    m = tmp_path / "mesures"
    rng = random.Random(SEED)
    posts_aleatoires(m, "x3", rng, range(7, 37), 2)
    posts_aleatoires(m, "x3", rng, range(0, 7), 2, facteur_likes=3.0, prefixe="w")
    f = fiche(run(tmp_path, [candidat("x3")]), "x3")
    assert f.pastilles["engagement"] in ("inhabituel", "tres_inhabituel")


def test_engagement_age_du_post_exactement_2_jours(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 37):
        post(m, "age", j(k), f"b{k}", 30 + k % 5, 1000, retweets=5 + k % 3, reponses=2 + k % 2)
    for i, age in enumerate((0, 1, 3, 4, 9)):                 # âges différents de 2 : écartés
        post(m, "age", j(1), f"vieux{i}", 150, 1000, retweets=30, reponses=10, age=age)
    f = fiche(run(tmp_path, [candidat("age")]), "age")
    assert f.pastilles["engagement"] == "insuffisant"        # aucun post de fenêtre retenu
    assert not any(p["post_id"].startswith("vieux") for p in f.posts)
    # mêmes posts à 2 jours : retenus et signalés
    for i in range(3):
        post(m, "age", j(2), f"ok{i}", 150, 1000, retweets=30, reponses=10, age=2)
    f = fiche(run(tmp_path, [candidat("age")]), "age")
    assert f.pastilles["engagement"] == "tres_inhabituel"


def releves_abonnes(rng, garder=lambda k: True):
    """Gains quotidiens N(1000, 300) de J-37 à aujourd'hui ; ne garde que les relevés `garder`."""
    total, releves = 50000.0, []
    for k in range(37, -1, -1):
        total += rng.gauss(1000, 300)
        if garder(k):
            releves.append((j(k), round(total)))
    return releves


def test_baseline_abonnes_sans_jours_interpoles_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    # baseline : un relevé tous les 5 jours ; fenêtre : 7 relevés quotidiens, même loi
    profils(m, "rare", releves_abonnes(random.Random(SEED), lambda k: k <= 7 or k % 5 == 0))
    f = fiche(run(tmp_path, [candidat("rare")]), "rare")
    assert f.pastilles["abonnes"] == "insuffisant"           # aucun intervalle d'un jour en baseline
    assert any(j(30) <= d <= j(8) for d, _ in f.serie_gains)   # jours répartis toujours affichés


def test_baseline_abonnes_quotidienne_habituel(tmp_path):
    m = tmp_path / "mesures"
    # même loi, relevés quotidiens : habituel (mesuré : 191/200 graines)
    profils(m, "quot", releves_abonnes(random.Random(SEED)))
    f = fiche(run(tmp_path, [candidat("quot")]), "quot")
    assert f.pastilles["abonnes"] == "habituel"


def test_reponses_un_seul_post_dans_la_fenetre_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    for h in ("un", "deux"):
        for k in range(7, 27):
            reponse(m, h, j(k), 25, part_moins_30j=0.05)
    for k in (1, 2):                                          # deux lignes, mais un seul post
        reponse(m, "un", j(k), 30, post_id="meme", part_moins_30j=0.6)
        reponse(m, "deux", j(k), 30, part_moins_30j=0.6)
    data = run(tmp_path, [candidat("un"), candidat("deux")])
    assert fiche(data, "un").pastilles["reponses"] == "insuffisant"
    assert fiche(data, "deux").pastilles["reponses"] == "tres_inhabituel"


def test_geo_une_seule_date_dans_la_fenetre_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    for h in ("un", "deux"):
        for k in range(7, 27):
            geo(m, h, j(k), 10, 5, 1, 4, 0)
    geo(m, "un", j(1), 40, 5, 25, 5, 5)                       # une seule date
    geo_fenetre(m, "deux", (20, 3, 12, 2, 3), (20, 2, 13, 3, 2))
    data = run(tmp_path, [candidat("un"), candidat("deux")])
    assert fiche(data, "un").pastilles["geo"] == "insuffisant"
    assert fiche(data, "deux").pastilles["geo"] == "tres_inhabituel"


def test_engagement_moins_de_3_posts_dans_la_fenetre_insuffisant(tmp_path):
    m = tmp_path / "mesures"
    for k in range(7, 37):
        post(m, "deux", j(k), f"b{k}", 30 + k % 5, 1000, retweets=5 + k % 3, reponses=2 + k % 2)
    for i in range(2):
        post(m, "deux", j(1 + i), f"w{i}", 150, 1000, retweets=30, reponses=10)
    f = fiche(run(tmp_path, [candidat("deux")]), "deux")
    assert f.pastilles["engagement"] == "insuffisant"
    # pastille hachurée : aucun post surligné, même au score individuel très élevé
    assert f.posts_anormaux == set()
    assert not any(p["anormal"] for p in f.posts)
