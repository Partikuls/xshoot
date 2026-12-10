import copy
from datetime import date, datetime, timezone

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot import run_daily
from xshoot.candidats import Candidat
from xshoot.collect import RapportEtape
from xshoot.rawstore import RawStore
from xshoot.run_daily import executer_jour
from xshoot.store import read_rows
from xshoot.treg import BudgetEpuise, TregError, TregResponse

JOUR = date(2026, 12, 9)
MAINTENANT = datetime(2026, 12, 9, 11, 0, 0, tzinfo=timezone.utc)
EP_PROFIL = "treg.x.user.profile"
EP_POSTS = "treg.x.search.posts"
ENTETE = "nom,parti,statut,handle,user_id,source_handle,handle_verifie,actif\n"


def candidat():
    return Candidat(nom="X", parti="P", statut="declare", handle="EmmanuelMacron", user_id="",
                    source_handle="s", handle_verifie="oui", actif=True)


def profil(b, q):
    body = copy.deepcopy(charger_fixture("treg_x_user_profile"))
    return TregResponse(body=body, call_id="c", cost_micro=190, served_by=body["_treg"]["served_by"])


def posts_vides(b, q):
    body = copy.deepcopy(charger_fixture("treg_x_search_posts"))
    body["output"]["posts"] = []
    body["output"]["next_cursor"] = None
    return TregResponse(body=body, call_id="c", cost_micro=10, served_by="x")


def test_budget_epuise_apres_les_profils(tmp_path):
    c = FakeTreg({EP_PROFIL: profil}, max_spend_micro=190)
    rapports = executer_jour(c, [candidat()], JOUR, tmp_path, RawStore(tmp_path / "brut"), MAINTENANT)
    journal = read_rows(tmp_path / "journal.csv")
    assert [(r["etape"], r["statut"]) for r in journal] == [
        ("profils", "ok"), ("posts", "budget_epuise"), ("reponses", "budget_epuise"),
        ("geo_reponses", "budget_epuise"), ("geo_abonnes", "budget_epuise")]
    assert journal[0]["date"] == "2026-12-09" and journal[0]["methode_version"] == "1.0"
    assert (journal[0]["ok"], journal[0]["appels"], journal[0]["cout_micro"]) == ("1", "1", "190")
    assert [r["appels"] for r in journal[1:]] == ["0"] * 4
    assert rapports.cause_budget == "plafond"
    assert read_rows(tmp_path / "posts.csv") == []


def lancer_main(tmp_path, monkeypatch, routes):
    (tmp_path / "candidats.csv").write_text(
        ENTETE + "X,P,declare,EmmanuelMacron,,s,oui,oui\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run_daily, "jeton_treg", lambda: "jeton")
    monkeypatch.setattr(run_daily, "TregClient", lambda token, max_spend: FakeTreg(routes, max_spend))
    return run_daily.main(["--jour", "2026-12-09"])


def test_main_code_1_si_tous_les_profils_echouent(tmp_path, monkeypatch, capsys):
    code = lancer_main(tmp_path, monkeypatch,
                       {EP_PROFIL: lambda b, q: TregError(500, "x"), EP_POSTS: posts_vides})
    assert code == 1
    journal = read_rows(tmp_path / "mesures" / "journal.csv")
    assert len(journal) == 5 and journal[0]["statut"] == "partiel" and journal[0]["echecs"] == "1"
    sortie = capsys.readouterr().out
    assert "profils" in sortie and "jeton" not in sortie
    assert "EmmanuelMacron : erreur Treg 500" in sortie


def test_main_code_2_si_solde_epuise(tmp_path, monkeypatch):
    code = lancer_main(tmp_path, monkeypatch,
                       {EP_PROFIL: profil, EP_POSTS: lambda b, q: BudgetEpuise("solde")})
    assert code == 2
    journal = read_rows(tmp_path / "mesures" / "journal.csv")
    assert [r["statut"] for r in journal] == ["ok"] + ["budget_epuise"] * 4


def test_main_code_0_si_profils_deja_faits(tmp_path, monkeypatch):
    routes = {EP_PROFIL: profil, EP_POSTS: posts_vides}
    assert lancer_main(tmp_path, monkeypatch, routes) == 0
    assert lancer_main(tmp_path, monkeypatch, routes) == 0
    assert read_rows(tmp_path / "mesures" / "journal.csv")[5]["ok"] == "0"


def test_resume_tronque_a_20_erreurs():
    r = RapportEtape("posts", erreurs=[f"h{i} : erreur Treg 500" for i in range(25)])
    lignes = run_daily.resume_etape(r)
    assert len(lignes) == 22 and lignes[-1] == "  … 5 autres"


def test_main_code_0_nominal(tmp_path, monkeypatch):
    assert lancer_main(tmp_path, monkeypatch, {EP_PROFIL: profil, EP_POSTS: posts_vides}) == 0

