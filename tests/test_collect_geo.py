import gzip
import json
from datetime import date

import pytest

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot.candidats import Candidat
from xshoot.collect.geo import collecter_geo_abonnes, collecter_geo_reponses
from xshoot.rawstore import RawStore
from xshoot.store import read_rows
from xshoot.treg import BudgetEpuise, TregError, TregResponse

LUNDI = date(2026, 10, 12)
MARDI = date(2026, 10, 13)
HANDLE = "JLMelenchon"
EP_FOLLOWERS = "anyapi.twitter.followers"
EP_TIKHUB = "tikhub.x.twitter-web-fetch-user-followers"
EP_PROFIL = "anyapi.x.user.profile"


def rep(body):
    return TregResponse(body=body, call_id="c", cost_micro=100, served_by="anyapi")


def candidat(handle=HANDLE, actif=True):
    return Candidat("Nom", "Parti", "declare", handle, "1", "src", "oui", actif)


def lancer_abonnes(tmp_path, routes, jour=LUNDI, candidats=None):
    c = FakeTreg(routes, 400_000)
    r = collecter_geo_abonnes(c, candidats or [candidat()], jour, tmp_path / "mesures",
                              RawStore(tmp_path / "brut"))
    return c, r


def test_abonnes_le_lundi_agregats(tmp_path):
    c, r = lancer_abonnes(tmp_path, {EP_FOLLOWERS: lambda b, q: rep(charger_fixture("anyapi_twitter_followers"))})
    assert (r.etape, r.ok, r.echecs) == ("geo_abonnes", 1, 0)
    assert c.calls[0][0] == EP_FOLLOWERS
    assert c.calls[0][1]["body"] == {"username": HANDLE, "limit": 200}
    [l] = read_rows(tmp_path / "mesures" / "geo.csv")
    assert l == {"date_mesure": "2026-10-12", "handle": HANDLE, "source": "abonnes", "n": "10",
                 "france": "4", "etranger": "2", "non_renseigne": "2", "fantaisiste": "2",
                 "pays": "Ukraine:1;États-Unis:1"}
    assert (tmp_path / "brut" / "2026-10-12.jsonl.gz").exists()


def test_abonnes_le_mardi_aucun_appel(tmp_path):
    c, r = lancer_abonnes(tmp_path, {}, jour=MARDI)
    assert c.calls == [] and r.ok == 0
    assert not (tmp_path / "mesures" / "geo.csv").exists()


def test_abonnes_pas_de_fuite(tmp_path):
    lancer_abonnes(tmp_path, {EP_FOLLOWERS: lambda b, q: rep(charger_fixture("anyapi_twitter_followers"))})
    texte = (tmp_path / "mesures" / "geo.csv").read_text(encoding="utf-8")
    for mot in ["abonne0", "Michigan", "Kyiv", "Paris", "Toulouse"]:
        assert mot not in texte


def test_abonnes_relance_sans_appel_et_inactifs_ignores(tmp_path):
    routes = {EP_FOLLOWERS: lambda b, q: rep(charger_fixture("anyapi_twitter_followers"))}
    lancer_abonnes(tmp_path, routes)
    c, r = lancer_abonnes(tmp_path, routes)
    assert c.calls == [] and len(read_rows(tmp_path / "mesures" / "geo.csv")) == 1
    c, _ = lancer_abonnes(tmp_path / "b", routes, candidats=[candidat(actif=False), candidat(handle="")])
    assert c.calls == []


def test_abonnes_repli_tikhub(tmp_path):
    tik = {"data": {"users": [{"screen_name": "x1", "location": "Paris"},
                              {"screen_name": "x2", "location": "Berlin, Allemagne"},
                              {"screen_name": "x3", "location": "Lyon"},
                              {"screen_name": "x4", "location": ""},
                              {"screen_name": "x5", "location": "Nantes"}]}}
    routes = {EP_FOLLOWERS: lambda b, q: rep({"output": {"found": False}}),
              EP_TIKHUB: lambda b, q: rep(tik)}
    c, r = lancer_abonnes(tmp_path, routes)
    assert c.calls[1][0] == EP_TIKHUB and c.calls[1][1]["query"] == {"screen_name": HANDLE}
    [l] = read_rows(tmp_path / "mesures" / "geo.csv")
    assert l["n"] == "5" and l["france"] == "3" and l["etranger"] == "1"
    assert "x1" not in (tmp_path / "mesures" / "geo.csv").read_text(encoding="utf-8")


def test_abonnes_erreur_treg_et_budget(tmp_path):
    c, r = lancer_abonnes(tmp_path, {EP_FOLLOWERS: lambda b, q: TregError(500)})
    assert r.echecs == 1 and HANDLE in r.erreurs[0] and r.ok == 0
    c = FakeTreg({EP_FOLLOWERS: lambda b, q: rep({})}, 0)
    with pytest.raises(BudgetEpuise):
        collecter_geo_abonnes(c, [candidat()], LUNDI, tmp_path / "m", RawStore(tmp_path / "b"))


def profil(loc):
    return rep({"output": {"found": True, "data": {"location": loc, "handle": "x"}}})


def lancer_reponses(tmp_path, fn, auteurs=None):
    c = FakeTreg({EP_PROFIL: fn}, 400_000)
    auteurs = auteurs if auteurs is not None else {HANDLE: ["a1", "a2", "a3", "a4", "a5"]}
    r = collecter_geo_reponses(c, auteurs, MARDI, tmp_path / "mesures", RawStore(tmp_path / "brut"))
    return c, r


def test_reponses_agregats_et_non_trouve(tmp_path):
    locs = {"a1": "Paris, France", "a2": "Kyiv Ukraine", "a3": "", "a5": "Lille"}

    def fn(body, q):
        if body["handle"] == "a4":
            return rep({"output": {"found": False}})
        return profil(locs[body["handle"]])
    c, r = lancer_reponses(tmp_path, fn)
    assert all(call[1]["body"].keys() == {"handle"} for call in c.calls) and len(c.calls) == 5
    assert (r.etape, r.ok, r.echecs) == ("geo_reponses", 1, 0)
    [l] = read_rows(tmp_path / "mesures" / "geo.csv")
    assert (l["source"], l["n"], l["france"], l["etranger"], l["non_renseigne"], l["pays"]) == \
        ("reponses", "5", "2", "1", "2", "Ukraine:1")
    texte = (tmp_path / "mesures" / "geo.csv").read_text(encoding="utf-8")
    assert not any(m in texte for m in ["a1", "a2", "Kyiv", "Paris"])
    with gzip.open(tmp_path / "brut" / "2026-10-13.jsonl.gz", "rt", encoding="utf-8") as f:
        assert len([json.loads(x) for x in f]) == 5


def test_reponses_echec_auteur_ignore_une_erreur_par_candidat(tmp_path):
    def fn(body, q):
        return TregError(404) if body["handle"] in ("a1", "a2") else profil("Lyon, France")
    auteurs = {HANDLE: ["a1", "a2", "a3", "a4", "a5", "a6", "a7"]}
    _, r = lancer_reponses(tmp_path, fn, auteurs=auteurs)
    [l] = read_rows(tmp_path / "mesures" / "geo.csv")
    assert l["n"] == "5" and l["france"] == "5"
    assert r.echecs == 1 and r.erreurs == [f"{HANDLE}: 2 profils en échec"]


def test_reponses_moins_de_5_profils_aucune_ligne(tmp_path):
    def fn(body, q):
        return TregError(404) if body["handle"] in ("a1", "a2") else profil("Lyon, France")
    _, r = lancer_reponses(tmp_path, fn)
    assert read_rows(tmp_path / "mesures" / "geo.csv") == []
    assert r.ok == 0 and r.erreurs == [f"{HANDLE}: 2 profils en échec",
                                       f"{HANDLE} : moins de 5 profils pour la géographie"]


def test_reponses_localisation_malformee_ignoree(tmp_path):
    def fn(body, q):
        if body["handle"] == "a1":
            return profil({"ville": "Paris"})
        if body["handle"] == "a2":
            return rep({"output": ["pas un objet"]})
        return profil("Lyon, France")
    auteurs = {HANDLE: ["a1", "a2", "a3", "a4", "a5", "a6", "a7"]}
    _, r = lancer_reponses(tmp_path, fn, auteurs=auteurs)
    [l] = read_rows(tmp_path / "mesures" / "geo.csv")
    assert l["n"] == "5" and l["france"] == "5"
    assert r.erreurs == [f"{HANDLE}: 2 profils en échec"]


def test_abonnes_moins_de_5_et_malformes(tmp_path):
    tik = {"data": {"users": [{"screen_name": "x1", "location": "Paris"},
                              {"screen_name": "x2", "location": {"pays": "FR"}},
                              {"screen_name": "x3", "location": "Lyon"}]}}
    routes = {EP_FOLLOWERS: lambda b, q: rep({"output": {"found": False}}),
              EP_TIKHUB: lambda b, q: rep(tik)}
    _, r = lancer_abonnes(tmp_path, routes)
    assert not (tmp_path / "mesures" / "geo.csv").exists() or \
        read_rows(tmp_path / "mesures" / "geo.csv") == []
    assert r.ok == 0 and r.erreurs == [f"{HANDLE} : 1 abonnés illisibles ignorés",
                                       f"{HANDLE} : moins de 5 profils pour la géographie"]


def test_reponses_relance_vide_et_budget(tmp_path):
    fn = lambda b, q: profil("France")
    lancer_reponses(tmp_path, fn)
    c, _ = lancer_reponses(tmp_path, fn)
    assert c.calls == [] and len(read_rows(tmp_path / "mesures" / "geo.csv")) == 1
    c, r = lancer_reponses(tmp_path / "v", fn, auteurs={HANDLE: []})
    assert c.calls == [] and r.ok == 0
    c = FakeTreg({EP_PROFIL: fn}, 0)
    with pytest.raises(BudgetEpuise):
        collecter_geo_reponses(c, {HANDLE: ["a"]}, MARDI, tmp_path / "z", RawStore(tmp_path / "zb"))
