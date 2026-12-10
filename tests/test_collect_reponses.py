import copy
import gzip
import json
from datetime import date

import pytest

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot.collect.reponses import collecter_reponses
from xshoot.rawstore import RawStore
from xshoot.store import read_rows
from xshoot.treg import BudgetEpuise, TregError, TregResponse

JOUR = date(2026, 10, 16)
HANDLE = "JLMelenchon"
ENDPOINT = "tikhub.x.twitter-web-fetch-post-comments"


def post(pid, reponses, est_reponse="False", handle=HANDLE):
    return {"date_mesure": JOUR.isoformat(), "handle": handle, "post_id": pid,
            "est_reponse": est_reponse, "reponses": reponses}


def reponse_tikhub(body):
    return TregResponse(body=body, call_id="c", cost_micro=100, served_by="tikhub")


def page2():
    body = copy.deepcopy(charger_fixture("tikhub_post_comments"))
    for t in body["data"]["thread"]:
        t["id"] = t["id"] + "0"
    del body["data"]["cursor"]
    return body


def deux_pages(_b, q):
    if q.get("cursor"):
        return reponse_tikhub(page2())
    return reponse_tikhub(charger_fixture("tikhub_post_comments"))


def client(fn):
    return FakeTreg({ENDPOINT: fn}, max_spend_micro=400_000)


def lancer(tmp_path, fn=deux_pages, posts=None, **kw):
    c = client(fn)
    posts = posts if posts is not None else {HANDLE: [post("1", "50")]}
    res = collecter_reponses(c, posts, JOUR, tmp_path / "mesures", RawStore(tmp_path / "brut"), **kw)
    return c, res


def test_deux_pages_une_ligne_et_brut_prive(tmp_path):
    c, (rapport, _) = lancer(tmp_path)
    assert (rapport.etape, rapport.ok, rapport.echecs, rapport.erreurs) == ("reponses", 1, 0, [])
    lignes = read_rows(tmp_path / "mesures" / "reponses.csv")
    assert len(lignes) == 1
    l = lignes[0]
    assert (l["date_mesure"], l["handle"], l["post_id"], l["n"]) == ("2026-10-16", HANDLE, "1", "16")
    assert l["part_dupliquees"] != "" and l["langues"] == "fr:1.0"
    assert l["part_moins_30j"] == "0.125"
    assert c.calls[0][1]["query"] == {"tweet_id": "1"}
    curseur = charger_fixture("tikhub_post_comments")["data"]["cursor"]
    assert c.calls[1][1]["query"] == {"tweet_id": "1", "cursor": curseur}
    assert len(c.calls) == 2
    with gzip.open(tmp_path / "brut" / "2026-10-16.jsonl.gz", "rt", encoding="utf-8") as f:
        brut = [json.loads(x) for x in f]
    assert len(brut) == 2
    assert set(brut[0]) == {"endpoint_id", "params", "body", "ecrit_le"}
    assert brut[0]["endpoint_id"] == ENDPOINT and brut[0]["params"] == {"tweet_id": "1"}
    assert "Jean84729361" in json.dumps(brut[0]["body"])


def test_aucune_donnee_de_citoyen_dans_mesures(tmp_path):
    lancer(tmp_path)
    texte = (tmp_path / "mesures" / "reponses.csv").read_text(encoding="utf-8")
    body = charger_fixture("tikhub_post_comments")
    interdits = ["citoyen", "Jean84729361", "texte de réponse"]
    for t in body["data"]["thread"]:
        interdits += [t["author"]["rest_id"], t["text"], t["id"]]
    for mot in interdits:
        assert mot not in texte
    assert not any((tmp_path / "mesures").glob("*.gz"))


def test_selection_deux_posts_hors_reponses(tmp_path):
    posts = {HANDLE: [post("1", "5"), post("2", "90", est_reponse="True"), post("3", "40"),
                      post("4", "40"), post("5", ""), post("6", "0"), post("7", "30")]}
    c, _ = lancer(tmp_path, posts=posts, fn=lambda b, q: reponse_tikhub(page2()))
    assert [x[1]["query"]["tweet_id"] for x in c.calls] == ["4", "3"]


def test_relance_sans_appel_ni_doublon(tmp_path):
    lancer(tmp_path)
    c, (rapport, auteurs) = lancer(tmp_path)
    assert c.calls == [] and rapport.ok == 0
    assert len(read_rows(tmp_path / "mesures" / "reponses.csv")) == 1


def test_erreur_treg_continue_et_budget_propage(tmp_path):
    def fn(b, q):
        if q["tweet_id"] == "1":
            return TregError(502, "x")
        return deux_pages(b, q)
    _, (rapport, _) = lancer(tmp_path, fn=fn, posts={HANDLE: [post("1", "9"), post("2", "5")]})
    assert (rapport.ok, rapport.echecs) == (1, 1)
    assert HANDLE in rapport.erreurs[0] and "502" in rapport.erreurs[0]
    assert [r["post_id"] for r in read_rows(tmp_path / "mesures" / "reponses.csv")] == ["2"]

    def epuise(b, q):
        return BudgetEpuise("plafond")
    with pytest.raises(BudgetEpuise):
        lancer(tmp_path / "b", fn=epuise)


def test_fil_vide_n_ecrit_aucune_ligne(tmp_path):
    def vide(_b, q):
        body = copy.deepcopy(charger_fixture("tikhub_post_comments"))
        body["data"]["thread"] = []
        body["data"].pop("cursor", None)
        return reponse_tikhub(body)
    _, (rapport, _) = lancer(tmp_path, fn=vide)
    assert (rapport.ok, rapport.echecs) == (0, 1)
    assert rapport.erreurs == [f"{HANDLE} : aucune réponse récupérée pour 1"]
    assert read_rows(tmp_path / "mesures" / "reponses.csv") == []


def test_trois_pages_maximum(tmp_path):
    def toujours_suite(b, q):
        body = page2()
        body["data"]["cursor"] = "encore"
        n = len(q.get("cursor", ""))
        for t in body["data"]["thread"]:
            t["id"] = t["id"] + str(n)
        return reponse_tikhub(body)
    c, _ = lancer(tmp_path, fn=toujours_suite)
    assert len(c.calls) == 3


def test_doublons_entre_pages_dedupliques(tmp_path):
    def memes(b, q):
        body = copy.deepcopy(charger_fixture("tikhub_post_comments"))
        if q.get("cursor"):
            del body["data"]["cursor"]
        return reponse_tikhub(body)
    _, (rapport, auteurs) = lancer(tmp_path, fn=memes)
    # 8 réponses distinctes (16 sans déduplication) : sous le minimum de 10, aucune ligne
    assert (rapport.ok, rapport.echecs) == (0, 1)
    assert rapport.erreurs == [f"{HANDLE} : moins de 10 réponses pour 1"]
    assert read_rows(tmp_path / "mesures" / "reponses.csv") == []
    assert auteurs == {}


def test_echantillon_de_pseudos_en_memoire_seulement(tmp_path):
    _, (_, auteurs) = lancer(tmp_path)
    assert len(auteurs[HANDLE]) == 7 == len(set(auteurs[HANDLE]))
    assert set(auteurs[HANDLE]) <= {f"citoyen{i}" for i in range(8)} | {"Jean84729361"}
    _, (_, encore) = lancer(tmp_path / "autre")
    assert encore == auteurs
    _, (_, deux) = lancer(tmp_path / "k", auteurs_par_handle=2)
    assert len(deux[HANDLE]) == 2


def sans_date(_b, q):
    body = page2() if q.get("cursor") else charger_fixture("tikhub_post_comments")
    del body["data"]["created_at"]
    return reponse_tikhub(body)


def test_date_du_post_depuis_posts_csv_quand_le_fournisseur_l_omet(tmp_path):
    p = {**post("1", "50"), "cree_utc": "2026-10-14T14:58:17+00:00"}
    _, (rapport, _) = lancer(tmp_path, fn=sans_date, posts={HANDLE: [p]})
    assert (rapport.ok, rapport.echecs) == (1, 0)
    l = read_rows(tmp_path / "mesures" / "reponses.csv")[0]
    assert l["n"] == "16" and l["part_rafale_5min"] == "0.25"


def test_sans_aucune_date_rafale_nulle(tmp_path):
    _, (rapport, _) = lancer(tmp_path, fn=sans_date)
    assert rapport.ok == 1
    assert read_rows(tmp_path / "mesures" / "reponses.csv")[0]["part_rafale_5min"] == "0.0"


def test_corps_illisible_echec_et_post_suivant(tmp_path):
    def fn(b, q):
        if q["tweet_id"] == "1":
            return reponse_tikhub({"data": None})
        return deux_pages(b, q)
    _, (rapport, _) = lancer(tmp_path, fn=fn, posts={HANDLE: [post("1", "90"), post("2", "50")]})
    assert (rapport.ok, rapport.echecs) == (1, 1)
    assert rapport.erreurs == [f"{HANDLE} : réponse du fournisseur illisible"]
    assert [r["post_id"] for r in read_rows(tmp_path / "mesures" / "reponses.csv")] == ["2"]
