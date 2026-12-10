from datetime import UTC, date, datetime

import pytest

from tests.fake_treg import charger_fixture
from xshoot.signals.geo import classer_localisation
from xshoot.signals.reponses import Reponse, parse_tikhub_thread, stats_reponses
from xshoot.signals.snowflake import date_creation_depuis_id


def test_snowflake():
    assert date_creation_depuis_id("1675232079141916674").date() == date(2023, 7, 1)
    assert date_creation_depuis_id("80820758") is None


def test_stats_reponses_fixture():
    post, rep, cursor = parse_tikhub_thread(charger_fixture("tikhub_post_comments"))
    assert len(rep) == 8 and cursor and post.isoformat().startswith("2026-10-14T14:58:17")
    s = stats_reponses(post, rep)
    assert s.n == 8
    assert s.part_moins_30j == 0.125
    assert s.part_moins_90j == 0.25
    assert s.part_anciens == 0.25
    assert s.part_photo_defaut == 0.125
    assert s.part_pseudo_genere == 0.125
    assert s.part_dupliquees == 0.0      # « Honteux, démission ! » : 2 mots, trop court
    assert s.part_rafale_5min == 0.25
    assert s.langues == {"fr": 1.0}


def _rep(i, auteur, texte, langue="fr", cree=None):
    return Reponse(str(i), auteur, f"user{auteur}", "https://x/p.jpg",
                   cree or datetime(2026, 10, 14, 16, tzinfo=UTC), langue, texte)


def test_doublon_meme_auteur_ne_compte_pas():
    post = datetime(2026, 10, 14, 15, tzinfo=UTC)
    s = stats_reponses(post, [_rep(1, "1675232079141916674", "Bravo à tous !"),
                              _rep(2, "1675232079141916674", "Bravo à tous !")])
    assert s.part_dupliquees == 0.0


def test_doublon_auteurs_distincts_texte_normalise():
    post = datetime(2026, 10, 14, 15, tzinfo=UTC)
    s = stats_reponses(post, [_rep(1, "1675232079141916674", "@A Très bien joué Marine https://t.co/x"),
                              _rep(2, "1675232079141916675", "tres bien joue marine !!"),
                              _rep(3, "1675232079141916676", "autre chose complètement différente ici")])
    assert s.part_dupliquees == pytest.approx(2 / 3)


def test_doublon_texte_long_auteurs_distincts():
    post = datetime(2026, 10, 14, 15, tzinfo=UTC)
    texte = "Votez pour le seul candidat honnête"
    s = stats_reponses(post, [_rep(1, "1675232079141916674", texte),
                              _rep(2, "1675232079141916675", texte),
                              _rep(3, "1675232079141916676", "Rien à voir avec le reste")])
    assert s.part_dupliquees == pytest.approx(2 / 3)


def test_doublon_texte_court_ignore():
    post = datetime(2026, 10, 14, 15, tzinfo=UTC)
    s = stats_reponses(post, [_rep(1, "1675232079141916674", "Bravo Marine !"),
                              _rep(2, "1675232079141916675", "Bravo Marine !")])
    assert s.n == 2 and s.part_dupliquees == 0.0


def test_stats_vides():
    s = stats_reponses(datetime.now(UTC), [])
    assert s.n == 0 and s.part_moins_30j == 0.0 and s.langues == {}


def test_thread_vide():
    post, rep, cursor = parse_tikhub_thread(
        {"data": {"created_at": "Wed Oct 14 14:58:17 +0000 2026", "thread": [], "cursor": ""}})
    assert rep == [] and cursor is None


@pytest.mark.parametrize("txt,attendu", [
    ("Paris, France", ("france", None)), ("Toulouse", ("france", None)), ("", ("non_renseigne", None)),
    ("   ", ("non_renseigne", None)), ("Michigan, USA", ("etranger", "États-Unis")),
    ("Kyiv Ukraine", ("etranger", "Ukraine")), ("A ta gauche", ("fantaisiste", None)),
    ("🚩🌍", ("fantaisiste", None)), ("Île-de-France", ("france", None)),
    ("Bruxelles, Belgique", ("etranger", "Belgique")),
    ("Londres, UK", ("etranger", "Royaume-Uni")), ("Focus on it", ("fantaisiste", None)),
    ("Montréal, Canada", ("etranger", "Canada")),
])
def test_classer_localisation(txt, attendu):
    assert classer_localisation(txt) == attendu


def test_thread_ignore_les_entrees_malformees_et_lang_vide_devient_und():
    base = charger_fixture("tikhub_post_comments")
    ok = base["data"]["thread"][0]
    sans_auteur = {k: v for k, v in ok.items() if k != "author"}
    sans_rest_id = {**ok, "author": {"screen_name": "x"}}
    sans_date = {k: v for k, v in ok.items() if k != "created_at"}
    id_non_numerique = {**ok, "id": "abc"}
    sans_lang = {**ok, "id": "99", "lang": ""}
    body = {"data": {"created_at": base["data"]["created_at"], "cursor": None,
                     "thread": [sans_auteur, sans_rest_id, sans_date, id_non_numerique,
                                "pas un dict", ok, sans_lang]}}
    _, rep, _ = parse_tikhub_thread(body)
    assert [r.id for r in rep] == [ok["id"], "99"]
    assert rep[1].langue == "und"


def test_thread_sans_created_at_date_du_post_none():
    body = charger_fixture("tikhub_post_comments")
    del body["data"]["created_at"]
    post, rep, _ = parse_tikhub_thread(body)
    assert post is None and len(rep) == 8
    assert stats_reponses(None, rep).part_rafale_5min == 0.0
