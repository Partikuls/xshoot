import copy
from datetime import date, datetime, timezone

import pytest

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot.candidats import Candidat
from xshoot.collect.profils import collecter_profils
from xshoot.store import read_rows
from xshoot.treg import BudgetEpuise, TregError, TregResponse

JOUR = date(2026, 12, 9)
MAINTENANT = datetime(2026, 12, 9, 11, 12, 2, tzinfo=timezone.utc)


def candidat(handle="EmmanuelMacron", user_id="", actif=True):
    return Candidat(nom="X", parti="P", statut="declare", handle=handle, user_id=user_id,
                    source_handle="s", handle_verifie="oui", actif=actif)


def reponse(**sortie):
    body = copy.deepcopy(charger_fixture("treg_x_user_profile"))
    body["output"].update(sortie)
    return TregResponse(body=body, call_id="abc123", cost_micro=190,
                        served_by=body["_treg"]["served_by"])


def client(fn=None):
    return FakeTreg({"treg.x.user.profile": fn or (lambda b, q: reponse())}, max_spend_micro=400_000)


def test_ecrit_une_ligne_par_candidat(tmp_path):
    c = client()
    rapport = collecter_profils(c, [candidat()], JOUR, tmp_path, MAINTENANT)
    assert (rapport.etape, rapport.ok, rapport.echecs, rapport.erreurs) == ("profils", 1, 0, [])
    [ligne] = read_rows(tmp_path / "profils.csv")
    assert ligne["date"] == "2026-12-09"
    assert ligne["handle"] == "EmmanuelMacron"
    assert ligne["user_id"] == "1976143068"
    assert ligne["abonnes"] == "11075816"
    assert ligne["fournisseur"] == "crawl4ai.x.user.profile"
    assert ligne["call_id"] == "abc123"
    assert ligne["horodatage_utc"] == "2026-12-09T11:12:02+00:00"
    endpoint, kw = c.calls[0]
    assert endpoint == "treg.x.user.profile"
    assert kw["body"] == {"username": "EmmanuelMacron"}
    assert kw["headers"] == {"X-Treg-Route-Max-Cost": "0.01"}


def test_relance_meme_jour_n_ajoute_rien(tmp_path):
    c = client()
    collecter_profils(c, [candidat()], JOUR, tmp_path, MAINTENANT)
    rapport = collecter_profils(c, [candidat()], JOUR, tmp_path, MAINTENANT)
    assert len(read_rows(tmp_path / "profils.csv")) == 1
    assert len(c.calls) == 1
    assert (rapport.ok, rapport.echecs) == (0, 0)


def test_abonnes_absents_echec_sans_ligne(tmp_path):
    rapport = collecter_profils(client(lambda b, q: reponse(followers=None)), [candidat()],
                                JOUR, tmp_path, MAINTENANT)
    assert rapport.echecs == 1 and rapport.ok == 0
    assert "EmmanuelMacron" in rapport.erreurs[0]
    assert read_rows(tmp_path / "profils.csv") == []


def test_user_id_different_aucune_ligne(tmp_path):
    rapport = collecter_profils(client(), [candidat(user_id="999")], JOUR, tmp_path, MAINTENANT)
    assert rapport.echecs == 1
    assert "user_id différent" in rapport.erreurs[0]
    assert read_rows(tmp_path / "profils.csv") == []


def test_ignore_inactifs_et_handles_vides(tmp_path):
    c = client()
    rapport = collecter_profils(c, [candidat(actif=False), candidat(handle="")], JOUR,
                                tmp_path, MAINTENANT)
    assert c.calls == [] and (rapport.ok, rapport.echecs) == (0, 0)


def test_erreur_treg_n_arrete_pas_les_autres(tmp_path):
    def route(body, q):
        return TregError(404) if body["username"] == "perdu" else reponse()
    rapport = collecter_profils(client(route), [candidat("perdu"), candidat()], JOUR,
                                tmp_path, MAINTENANT)
    assert (rapport.ok, rapport.echecs) == (1, 1)
    assert "perdu" in rapport.erreurs[0]
    assert [r["handle"] for r in read_rows(tmp_path / "profils.csv")] == ["EmmanuelMacron"]


def test_budget_epuise_remonte(tmp_path):
    with pytest.raises(BudgetEpuise):
        collecter_profils(client(lambda b, q: BudgetEpuise("plafond")), [candidat()],
                          JOUR, tmp_path, MAINTENANT)


def test_valeurs_malformees(tmp_path):
    def fn(b, q):
        if b["username"] == "Illisible":
            return reponse(followers="beaucoup")
        if b["username"] == "Liste":
            return TregResponse(body={"output": ["x"]}, call_id="c", cost_micro=1, served_by="p")
        return reponse(following="n/a", posts_count={"x": 1})
    rapport = collecter_profils(client(fn), [candidat("Illisible"), candidat("Liste"), candidat()],
                                JOUR, tmp_path, MAINTENANT)
    assert (rapport.ok, rapport.echecs) == (1, 2)
    assert rapport.erreurs == ["Illisible : nombre d'abonnés illisible",
                               "Liste : réponse du fournisseur illisible"]
    [ligne] = read_rows(tmp_path / "profils.csv")
    assert (ligne["handle"], ligne["abonnes"], ligne["abonnements"], ligne["posts"]) == \
        ("EmmanuelMacron", "11075816", "", "")


def test_abonnes_flottant_entier_accepte(tmp_path):
    collecter_profils(client(lambda b, q: reponse(followers=1234.0, following="56")),
                      [candidat()], JOUR, tmp_path, MAINTENANT)
    [ligne] = read_rows(tmp_path / "profils.csv")
    assert (ligne["abonnes"], ligne["abonnements"]) == ("1234", "56")
