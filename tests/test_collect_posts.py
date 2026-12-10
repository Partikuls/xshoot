import copy
from datetime import date

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot.candidats import Candidat
from xshoot.collect.posts import collecter_posts
from xshoot.store import read_rows
from xshoot.treg import BudgetEpuise, TregError, TregResponse

JOUR = date(2026, 10, 17)   # posts de la fixture créés le 15/10 = J-2
HANDLE = "JLMelenchon"


def candidat(handle=HANDLE, actif=True):
    return Candidat(nom="X", parti="P", statut="declare", handle=handle, user_id="",
                    source_handle="s", handle_verifie="oui", actif=actif)


def page(posts=None, cursor=None):
    body = copy.deepcopy(charger_fixture("treg_x_search_posts"))
    if posts is not None:
        body["output"]["posts"] = posts
    body["output"]["next_cursor"] = cursor
    return TregResponse(body=body, call_id="c", cost_micro=100, served_by=body["_treg"]["served_by"])


def deux_pages(b, q):
    if b.get("cursor"):
        return page(posts=[], cursor=None)
    return page(cursor="suite")


def client(fn):
    return FakeTreg({"treg.x.search.posts": fn}, max_spend_micro=400_000)


def test_ecrit_les_posts_et_la_requete_j_moins_2(tmp_path):
    c = client(deux_pages)
    rapport, par_handle = collecter_posts(c, [candidat()], JOUR, tmp_path)
    assert (rapport.etape, rapport.ok, rapport.echecs, rapport.erreurs) == ("posts", 3, 0, [])
    lignes = read_rows(tmp_path / "posts.csv")
    assert len(lignes) == 3
    p = lignes[0]
    assert p["date_mesure"] == "2026-10-17" and p["handle"] == HANDLE
    assert (p["likes"], p["vues"], p["abonnes_auteur"], p["est_reponse"]) == \
        ("2120", "80483", "2760430", "False")
    assert p["cree_utc"] == "2026-10-15T16:38:00+00:00"
    assert p["fournisseur"] == "anyapi.x.search.posts"
    assert "text" not in p
    assert len(par_handle[HANDLE]) == 3
    assert c.calls[0][1]["body"]["q"] == \
        f"from:{HANDLE} since:2026-10-15 until:2026-10-16 -filter:nativeretweets"
    assert c.calls[1][1]["body"] == {"q": c.calls[0][1]["body"]["q"], "cursor": "suite"}
    assert len(c.calls) == 2


def test_relance_sans_doublon_et_renvoie_les_lignes_du_jour(tmp_path):
    collecter_posts(client(deux_pages), [candidat()], JOUR, tmp_path)
    rapport, par_handle = collecter_posts(client(deux_pages), [candidat()], JOUR, tmp_path)
    assert rapport.ok == 0
    assert len(read_rows(tmp_path / "posts.csv")) == 3
    assert len(par_handle[HANDLE]) == 3


def test_ignore_un_autre_auteur(tmp_path):
    posts = copy.deepcopy(charger_fixture("treg_x_search_posts")["output"]["posts"])
    posts[1]["authorUsername"] = "Quelquun"
    posts[2]["authorUsername"] = HANDLE.lower()
    c = client(lambda b, q: page(posts=posts))
    rapport, par_handle = collecter_posts(c, [candidat()], JOUR, tmp_path)
    assert rapport.ok == 2
    assert len(par_handle[HANDLE]) == 2


def test_champ_absent_donne_chaine_vide(tmp_path):
    posts = copy.deepcopy(charger_fixture("treg_x_search_posts")["output"]["posts"])[:1]
    del posts[0]["viewCount"]
    del posts[0]["isReply"]
    collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()], JOUR, tmp_path)
    [p] = read_rows(tmp_path / "posts.csv")
    assert p["vues"] == "" and p["est_reponse"] == ""


def test_arret_apres_5_pages(tmp_path):
    n = {"i": 0}

    def fn(b, q):
        n["i"] += 1
        posts = copy.deepcopy(charger_fixture("treg_x_search_posts")["output"]["posts"])
        for p in posts:
            p["id"] = f"{n['i']}-{p['id']}"
        return page(posts=posts, cursor="encore")

    c = client(fn)
    rapport, _ = collecter_posts(c, [candidat()], JOUR, tmp_path)
    assert len(c.calls) == 5 and rapport.ok == 15


def test_ignore_inactif_et_sans_handle(tmp_path):
    c = client(deux_pages)
    collecter_posts(c, [candidat(actif=False), candidat(handle="")], JOUR, tmp_path)
    assert c.calls == []


def test_erreur_treg_est_un_echec_et_continue(tmp_path):
    def fn(b, q):
        if "Rate" in b["q"]:
            return TregError(502, "x")
        return page()

    c = client(fn)
    rapport, par_handle = collecter_posts(c, [candidat("Rate"), candidat()], JOUR, tmp_path)
    assert rapport.echecs == 1 and "Rate" in rapport.erreurs[0]
    assert rapport.ok == 3 and "Rate" not in par_handle


def test_budget_epuise_se_propage(tmp_path):
    import pytest
    c = FakeTreg({"treg.x.search.posts": lambda b, q: page()}, max_spend_micro=0)
    with pytest.raises(BudgetEpuise):
        collecter_posts(c, [candidat()], JOUR, tmp_path)


def fixture_posts():
    return copy.deepcopy(charger_fixture("treg_x_search_posts")["output"]["posts"])


def test_retweets_ecartes(tmp_path):
    posts = fixture_posts()
    posts[0]["text"] = "RT @quelquun: texte d'origine"
    rapport, par_handle = collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()],
                                          JOUR, tmp_path)
    assert (rapport.ok, rapport.echecs) == (2, 0)
    ids = [r["post_id"] for r in read_rows(tmp_path / "posts.csv")]
    assert posts[0]["id"] not in ids and len(ids) == 2


# 2026-10-15 00:00:00 UTC et 2026-10-16 00:00:00 UTC
DEBUT_J2, DEBUT_J1 = 1792022400, 1792108800


def test_seuls_les_posts_crees_a_j_moins_2_sont_gardes(tmp_path):
    posts = fixture_posts()
    posts[0]["createdUtc"] = DEBUT_J2              # borne incluse
    posts[1]["createdUtc"] = DEBUT_J1              # borne exclue (J-1)
    posts[2]["createdUtc"] = DEBUT_J2 - 1          # J-3
    rapport, _ = collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()], JOUR,
                                 tmp_path)
    assert (rapport.ok, rapport.echecs) == (1, 0)
    assert [r["post_id"] for r in read_rows(tmp_path / "posts.csv")] == [posts[0]["id"]]


def test_post_hors_plage_non_marque_comme_vu(tmp_path):
    posts = fixture_posts()
    posts[1]["createdUtc"] = DEBUT_J1 + 3600       # J-1 aujourd'hui : relevé demain
    collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()], JOUR, tmp_path)
    lendemain = date(2026, 10, 18)
    rapport, _ = collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()],
                                 lendemain, tmp_path)
    assert rapport.ok == 1
    lignes = read_rows(tmp_path / "posts.csv")
    assert [(r["post_id"], r["date_mesure"]) for r in lignes][-1] == \
        (posts[1]["id"], "2026-10-18")


def test_valeur_malformee_ignore_le_post_seulement(tmp_path):
    posts = fixture_posts()
    posts[0]["createdUtc"] = "hier"
    posts[1]["likeCount"] = "beaucoup"
    posts.append("pas un post")
    rapport, par_handle = collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()],
                                          JOUR, tmp_path)
    assert (rapport.ok, rapport.echecs) == (1, 3)
    assert rapport.erreurs == [
        f"{HANDLE} : post {posts[0]['id']} ignoré (valeur illisible : createdUtc)",
        f"{HANDLE} : post {posts[1]['id']} ignoré (valeur illisible : likeCount)",
        f"{HANDLE} : élément illisible ignoré"]
    assert [r["post_id"] for r in read_rows(tmp_path / "posts.csv")] == [posts[2]["id"]]
    assert len(par_handle[HANDLE]) == 1


def test_compteur_flottant_entier_accepte(tmp_path):
    posts = fixture_posts()[:1]
    posts[0]["viewCount"] = 80483.0
    posts[0]["likeCount"] = 12.5
    collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()], JOUR, tmp_path)
    assert read_rows(tmp_path / "posts.csv") == []
    posts[0]["likeCount"] = 2120
    collecter_posts(client(lambda b, q: page(posts=posts)), [candidat()], JOUR, tmp_path)
    [p] = read_rows(tmp_path / "posts.csv")
    assert (p["likes"], p["vues"]) == ("2120", "80483")
