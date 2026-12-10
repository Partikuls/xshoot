import copy
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.fake_treg import FakeTreg, charger_fixture
from xshoot import METHODE_VERSION, config
from xshoot.candidats import Candidat
from xshoot.collect.geo import collecter_geo_abonnes, collecter_geo_reponses
from xshoot.collect.profils import COLONNES as COL_PROFILS
from xshoot.collect.reponses import collecter_reponses
from xshoot.rawstore import RawStore
from xshoot.scoring import FicheCandidat, SiteData, calculer
from xshoot.site import build
from xshoot.site.build import construire_site
from xshoot.store import append_rows
from xshoot.treg import TregResponse

CHANGELOG = Path(__file__).resolve().parents[1] / "docs" / "methode-changelog.md"
GENERE = datetime(2026, 12, 9, 8, 30, tzinfo=timezone.utc)
D0 = date(2026, 12, 1)
LIBELLES = {"habituel", "inhabituel", "très inhabituel", "données insuffisantes"}
MOTS_INTERDITS = ["acheté", "bots achetés", "fraude"]
INFO = "Un indice n'est pas une preuve."
A_SON_INSU = ("Un compte peut être suivi, aimé ou amplifié par des tiers à son insu, "
              "y compris par des adversaires.")


def candidat(nom, handle="", statut="declare", parti="Parti"):
    return Candidat(nom=nom, parti=parti, statut=statut, handle=handle, user_id="",
                    source_handle="s", handle_verifie="oui", actif=True)


def fiche(c, pastilles=None, scores=None, **kw):
    pastilles = pastilles or {f: "insuffisant" for f in ("abonnes", "engagement", "reponses", "geo")}
    valeurs = dict(
        candidat=c, abonnes=12345 if c.handle else None, pastilles=pastilles,
        score_max=scores or {f: None for f in pastilles},
        serie_gains=[], jours_anormaux=set(), posts=[], posts_anormaux=set(), reponses_7j={},
        reponses_moyenne_candidats={}, geo_7j={}, langues_7j={}, evenements=[])
    valeurs.update(kw)
    return FicheCandidat(**valeurs)


def mesures_min(tmp_path) -> Path:
    mesures = tmp_path / "mesures"
    append_rows(mesures / "profils.csv", COL_PROFILS,
                [{"date": "2026-12-09", "handle": "HandleA", "abonnes": "12345"}])
    return mesures


def construire(tmp_path, fiches, mesures=None) -> Path:
    sortie = tmp_path / "sortie"
    construire_site(SiteData(fiches=fiches, genere_le=GENERE, methode_version=METHODE_VERSION),
                    sortie, mesures or mesures_min(tmp_path), CHANGELOG)
    return sortie


def lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


def pages_html(sortie: Path) -> list[Path]:
    return sorted(sortie.rglob("*.html"))


def trois_fiches():
    return [fiche(candidat("Alice Avec", "HandleA")),
            fiche(candidat("Bruno Sans", "", statut="pressenti")),
            fiche(candidat("Chloé Retirée", "HandleC", statut="non_retenu"))]


def lignes_tableau(html: str, id_table: str) -> list[str]:
    tableau = html.split(f'id="{id_table}"', 1)[1].split("</table>", 1)[0]
    return re.findall(r"<tr data-nom.*?</tr>", tableau, flags=re.S)


def blocs_details(html: str) -> list[str]:
    return re.findall(r"<details.*?</details>", html, flags=re.S)


# --- accueil ------------------------------------------------------------------------------------

def test_accueil_lignes_pastilles_et_non_retenus(tmp_path):
    index = lire(construire(tmp_path, trois_fiches()) / "index.html")
    assert "pas de compte X" in index
    assert "Candidatures retirées ou non retenues" in index
    principales = lignes_tableau(index, "candidats")
    retirees = lignes_tableau(index, "non-retenus")
    assert len(principales) == 2 and len(retirees) == 1
    assert "Chloé Retirée" in retirees[0] and not any("Chloé" in l for l in principales)
    for ligne in principales + retirees:
        if "pas de compte X" in ligne:
            assert ligne.count('class="pastille p-sans_objet"') == 4
        else:
            libelles = re.findall(r'<span class="pastille p-[a-z_]+">([^<]+)</span>', ligne)
            assert len(libelles) == 4 and set(libelles) <= LIBELLES
        assert re.findall(r'<td class="indice" data-famille="([^"]+)">', ligne) == [
            "Abonnés", "Engagement", "Qui répond", "Géographie &amp; langues"]
        assert 'data-libelle="Parti"' in ligne and 'data-libelle="Abonnés sur X"' in ligne
    assert '<div class="defile" tabindex="0" role="region" aria-label="Tableau des candidats">' \
        in index
    assert '<div class="tri" role="group" aria-labelledby="tri-libelle" hidden>' in index
    assert '<span id="tri-libelle">' in index


def test_pastilles_libelles_exacts(tmp_path):
    p = {"abonnes": "habituel", "engagement": "inhabituel", "reponses": "tres_inhabituel",
         "geo": "insuffisant"}
    sortie = construire(tmp_path, [fiche(candidat("Alice", "HandleA"), pastilles=p)])
    [ligne] = lignes_tableau(lire(sortie / "index.html"), "candidats")
    page = lire(sortie / "candidats" / "handlea.html")
    for attendu in ['<span class="pastille p-habituel">habituel</span>',
                    '<span class="pastille p-inhabituel">inhabituel</span>',
                    '<span class="pastille p-tres_inhabituel">très inhabituel</span>',
                    '<span class="pastille p-insuffisant">données insuffisantes</span>']:
        assert attendu in ligne
        assert page.count(attendu) == 2     # rappel en en-tête + titre du panneau


def test_accueil_ordre_initial_anomalie_puis_nom_et_attributs_tri(tmp_path):
    hab = {f: "habituel" for f in ("abonnes", "engagement", "reponses", "geo")}
    rouge = {**hab, "geo": "tres_inhabituel"}
    orange = {**hab, "abonnes": "inhabituel"}
    fiches = [
        fiche(candidat("Zoé", "z"), pastilles=hab, scores={"abonnes": 1.0}),
        fiche(candidat("Éric", "e"), pastilles=orange, scores={"abonnes": 3.5}),
        fiche(candidat("Anne", "a"), pastilles=hab, scores={"abonnes": 1.0}),
        fiche(candidat("Marc", "m"), pastilles=rouge, scores={"geo": 6.0}),
        fiche(candidat("Sans Compte")),
    ]
    index = lire(construire(tmp_path, fiches) / "index.html")
    noms = re.findall(r'<tr data-nom="([^"]+)"', index)
    assert noms == ["Marc", "Éric", "Anne", "Zoé", "Sans Compte"]
    ligne = lignes_tableau(index, "candidats")[0]
    assert 'data-abonnes="12345"' in ligne and 'data-anomalie="1,0,6.0"' in ligne
    assert 'data-abonnes="-1"' in lignes_tableau(index, "candidats")[-1]
    assert '<script src="tri.js"' in index
    assert "Comment c'est calculé" in index and 'href="methode.html"' in index
    assert INFO in index and A_SON_INSU in index and "9 décembre 2026" in index


def test_une_page_par_handle_en_minuscules(tmp_path):
    sortie = construire(tmp_path, trois_fiches())
    assert sorted(p.name for p in (sortie / "candidats").iterdir()) == ["handlea.html",
                                                                         "handlec.html"]
    index = lire(sortie / "index.html")
    assert 'href="candidats/handlea.html"' in index
    page = lire(sortie / "candidats" / "handlea.html")
    assert 'href="../style.css"' in page and 'href="../index.html"' in page
    assert "https://x.com/HandleA" in page


def test_fiche_quatre_panneaux_avec_info(tmp_path):
    sortie = construire(tmp_path, trois_fiches())
    for nom in ("handlea.html", "handlec.html"):
        page = lire(sortie / "candidats" / nom)
        blocs = blocs_details(page)
        assert len(blocs) == 4 == page.count("<details")
        assert all("<summary" in b and "ⓘ" in b and INFO in b and A_SON_INSU in b
                   for b in blocs)


def test_fiche_panneaux_avec_donnees(tmp_path):
    c = candidat("Alice", "HandleA")
    f = fiche(
        c, serie_gains=[(D0 + timedelta(days=i), 100.0 + i) for i in range(5)],
        jours_anormaux={D0 + timedelta(days=4)},
        posts=[{"post_id": "1", "cree_utc": "2026-12-01T10:00:00+00:00",
                "url": "https://x.com/HandleA/status/1", "likes_par_vue": 0.02, "anormal": False},
               {"post_id": "2", "cree_utc": "2026-12-02T10:00:00+00:00",
                "url": "https://x.com/HandleA/status/2", "likes_par_vue": 0.09, "anormal": True},
               {"post_id": "3", "cree_utc": "2026-12-03T10:00:00+00:00",
                "url": "javascript:alert(1)", "likes_par_vue": 0.08, "anormal": True},
               {"post_id": "4", "cree_utc": "2026-12-04T10:00:00+00:00",
                "url": "https://x.com/HandleA/status/4", "likes_par_vue": None, "anormal": False}],
        posts_anormaux={"2", "3"},
        reponses_7j={"part_moins_30j": 0.22, "part_dupliquees": 0.04},
        reponses_moyenne_candidats={"part_moins_30j": 0.09, "part_dupliquees": 0.02},
        geo_7j={"france": 0.6, "etranger": 0.1, "non_renseigne": 0.25, "fantaisiste": 0.05},
        langues_7j={"fr": 0.9, "en": 0.05, "qme": 0.05},
        evenements=[(D0 + timedelta(days=2), "Débat télévisé")])
    page = lire(construire(tmp_path, [f]) / "candidats" / "handlea.html")
    assert page.count('<rect class="barre') == 5
    assert page.count('<circle class="point') == 3
    assert 'href="https://x.com/HandleA/status/2"' in page
    assert "javascript:" not in page
    assert "Débat télévisé" in page
    assert "<strong>22 %</strong> · moyenne des candidats 9 %" in page
    assert 'class="jauge" style="width: 22.0%"' in page
    assert 'class="jauge reference" style="width: 9.0%"' in page
    assert 'class="valeur"' not in page                    # plus de SVG barre_comparee
    assert "<li>3 déc. 2026 : Débat télévisé</li>" in page   # événement lisible sans survol
    assert "survol" not in page
    assert "France" in page and "60 %" in page
    assert "français" in page and "90 %" in page


def test_echappement_du_nom(tmp_path):
    f = fiche(candidat("<script>alert(1)</script>", "HandleA", parti="<b>P</b>"))
    sortie = construire(tmp_path, [f])
    for page in pages_html(sortie):
        texte = lire(page)
        assert "<script>alert" not in texte and "<b>P</b>" not in texte
    assert "&lt;script&gt;" in lire(sortie / "index.html")
    assert "&lt;script&gt;" in lire(sortie / "candidats" / "handlea.html")


def test_trou_dans_la_serie_aucune_barre(tmp_path):     # Review Focus 5
    serie = [(D0, 100.0), (D0 + timedelta(days=1), None), (D0 + timedelta(days=2), 120.0)]
    f = fiche(candidat("Alice", "HandleA"), serie_gains=serie)
    page = lire(construire(tmp_path, [f]) / "candidats" / "handlea.html")
    assert page.count('<rect class="barre') == 2
    assert "2 déc. 2026 :" not in page


def test_profil_manquant_en_bout_de_chaine(tmp_path):    # Review Focus 5, de bout en bout
    mesures = tmp_path / "mesures"
    jours = [D0 + timedelta(days=i) for i in range(9) if i != 4]    # relevé du 5 déc. en échec
    append_rows(mesures / "profils.csv", COL_PROFILS,
                [{"date": d.isoformat(), "handle": "HandleA", "abonnes": str(1000 + 10 * i)}
                 for i, d in enumerate(jours)])
    ev = tmp_path / "evenements.csv"
    ev.write_text("date,handle,libelle\n", encoding="utf-8")
    data = calculer(mesures, [candidat("Alice", "HandleA")], ev, date(2026, 12, 9))
    construire_site(data, tmp_path / "sortie", mesures, CHANGELOG)
    page = lire(tmp_path / "sortie" / "candidats" / "handlea.html")
    assert page.count('<rect class="barre') == len(data.fiches[0].serie_gains)
    assert "+0 abonnés" not in page


def test_aucun_mot_de_verdict(tmp_path):
    niveaux = ["habituel", "inhabituel", "tres_inhabituel", "insuffisant"]
    fiches = [fiche(candidat(f"C{i}", f"h{i}"), pastilles={f: n for f in
                                                           ("abonnes", "engagement", "reponses",
                                                            "geo")})
              for i, n in enumerate(niveaux)]
    sortie = construire(tmp_path, fiches + [fiche(candidat("Sans"))])
    for page in pages_html(sortie):
        texte = lire(page).lower()
        for mot in MOTS_INTERDITS:
            assert mot not in texte, (page.name, mot)


# --- pages communes, liens ----------------------------------------------------------------------

def test_chaque_page_lang_titre_et_pied(tmp_path):
    sortie = construire(tmp_path, trois_fiches())
    noms = {p.relative_to(sortie).as_posix() for p in pages_html(sortie)}
    assert {"index.html", "methode.html", "mentions.html", "confidentialite.html",
            "candidats/handlea.html"} <= noms
    for page in pages_html(sortie):
        texte = lire(page)
        assert '<html lang="fr">' in texte
        assert re.search(r"<title>[^<]+</title>", texte)
        pied = texte.split("<footer", 1)[1]
        assert "Mis à jour le" in pied and f"méthode v{METHODE_VERSION}" in pied
        assert "CC BY 4.0" in pied and "Télécharger les données" in pied
        assert "mentions.html" in pied and "confidentialite.html" in pied


AUTORISES = ("https://x.com/", "https://www.cnil.fr/", "https://creativecommons.org/licenses/by/4.0/")


def test_aucune_ressource_externe(tmp_path):
    f = fiche(candidat("Alice", "HandleA"),
              posts=[{"post_id": "2", "cree_utc": "2026-12-02T10:00:00+00:00",
                      "url": "https://x.com/HandleA/status/2", "likes_par_vue": 0.09,
                      "anormal": True}], posts_anormaux={"2"})
    sortie = construire(tmp_path, [f, fiche(candidat("Sans"))])
    fichiers = pages_html(sortie) + sorted(sortie.rglob("*.css")) + sorted(sortie.rglob("*.js"))
    for chemin in fichiers:
        texte = lire(chemin)
        refs = re.findall(r'(?:href|src|action)\s*=\s*"([^"]*)"', texte)
        refs += re.findall(r"url\(\s*['\"]?([^)'\"]*)", texte)
        refs += re.findall(r"@import\s+['\"]([^'\"]+)", texte)
        for ref in refs:
            if re.match(r"(?i)^(https?:)?//", ref):
                assert ref.startswith(AUTORISES), (chemin.name, ref)
            assert not ref.lower().startswith("javascript:")
        assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=\"(https?:)?//", texte)
    assert (sortie / "style.css").exists() and (sortie / "tri.js").exists()


def test_methode_seuils_lus_dans_le_code(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SEUIL_ROUGE", 5.5)
    monkeypatch.setattr(config, "HISTORIQUE_MIN_JOURS", 21)
    texte = lire(construire(tmp_path, trois_fiches()) / "methode.html")
    assert "5,5" in texte and "21 jours" in texte
    for attendu in ["0,2", "500 vues", "20 mentions", "Treg", "9 décembre 2026",
                    "Nice", "4 mots", "une semaine sur 20", "À propos de ce compte",
                    f"v{METHODE_VERSION}", "méthode initiale", 'id="donnees"',
                    'href="donnees/profils.csv"', "propre passé", "moins de 10 réponses",
                    "moins de 5 profils"]:
        assert attendu in texte, attendu


@pytest.mark.parametrize("constante, valeur", [("SEUIL_ORANGE", 3.5), ("FENETRE_JOURS", 14)])
def test_frequence_du_hasard_ne_derive_pas(tmp_path, monkeypatch, constante, valeur):
    monkeypatch.setattr(config, constante, valeur)
    with pytest.raises(ValueError, match="une semaine sur 20"):
        construire(tmp_path, trois_fiches())


def test_mentions_et_confidentialite(tmp_path):
    sortie = construire(tmp_path, trois_fiches())
    mentions = lire(sortie / "mentions.html")
    for attendu in ["PARTIKULS", "SAS au capital de 3 000 €", "538 555 988 00038",
                    "1 venelle Louis Gallien, 44300 Nantes", config.CONTACT_EMAIL,
                    "Directeur de la publication : Khelil BEN OSMAN", "Cloudflare, Inc.",
                    "101 Townsend St, San Francisco, CA 94107"]:
        assert attendu in mentions, attendu
    confid = lire(sortie / "confidentialite.html")
    for attendu in ["2 août 2027", config.CONTACT_EMAIL, "CNIL", "cookie", "intérêt légitime",
                    "textes des réponses", "données de profil publiques"]:
        assert attendu in confid, attendu


def test_donnees_copiees_et_licence(tmp_path):
    mesures = mesures_min(tmp_path)
    (mesures / "posts.csv").write_text("date_mesure,handle\n2026-12-09,HandleA\n",
                                       encoding="utf-8")
    (mesures / "debug.csv").write_text("handle,pseudo\nHandleA,citoyen0\n", encoding="utf-8")
    sortie = construire(tmp_path, trois_fiches(), mesures)
    for nom in ("profils.csv", "posts.csv"):
        assert (sortie / "donnees" / nom).read_bytes() == (mesures / nom).read_bytes()
    assert sorted(p.name for p in (sortie / "donnees").iterdir()) == [
        "LICENCE.txt", "posts.csv", "profils.csv"]
    assert "debug" not in lire(sortie / "methode.html")
    licence = lire(sortie / "donnees" / "LICENCE.txt")
    assert "CC BY 4.0" in licence and "PARTIKULS — xshoot" in licence


# --- Review Focus 4 : aucune donnée de citoyen, de la collecte au site -------------------------

def _rep(body, fournisseur="tikhub"):
    return TregResponse(body=body, call_id="c", cost_micro=100, served_by=fournisseur)


def test_aucune_donnee_de_citoyen_dans_le_site(tmp_path):
    mesures, raw = tmp_path / "mesures", RawStore(tmp_path / "brut")
    handle, jour, lundi = "JLMelenchon", date(2026, 10, 16), date(2026, 10, 12)
    append_rows(mesures / "profils.csv", COL_PROFILS,
                [{"date": d.isoformat(), "handle": handle, "abonnes": str(1000 + i)}
                 for i, d in enumerate([lundi + timedelta(days=k) for k in range(5)])])
    fil = charger_fixture("tikhub_post_comments")
    page2 = copy.deepcopy(fil)
    for t in page2["data"]["thread"]:
        t["id"] += "0"
    del page2["data"]["cursor"]
    treg = FakeTreg({
        "tikhub.x.twitter-web-fetch-post-comments":
            lambda b, q: _rep(page2 if q.get("cursor") else fil),
        "anyapi.twitter.followers":
            lambda b, q: _rep(charger_fixture("anyapi_twitter_followers"), "anyapi"),
        "anyapi.x.user.profile":
            lambda b, q: _rep({"output": {"found": True, "data": {
                "handle": b["handle"], "location": "Kyiv, Ukraine"}}}, "anyapi"),
    }, 400_000)
    posts = {handle: [{"date_mesure": jour.isoformat(), "handle": handle, "post_id": "1",
                       "est_reponse": "False", "reponses": "50"}]}
    _, auteurs = collecter_reponses(treg, posts, jour, mesures, raw)
    collecter_geo_reponses(treg, auteurs, jour, mesures, raw)
    collecter_geo_abonnes(treg, [candidat("Jean-Luc", handle)], lundi, mesures, raw)
    assert auteurs[handle] and (mesures / "reponses.csv").exists() and (mesures / "geo.csv").exists()

    ev = tmp_path / "evenements.csv"
    ev.write_text("date,handle,libelle\n", encoding="utf-8")
    data = calculer(mesures, [candidat("Jean-Luc", handle)], ev, jour)
    sortie = tmp_path / "sortie"
    construire_site(data, sortie, mesures, CHANGELOG)

    interdits = {"citoyen", "abonne0", "Jean84729361", "Kyiv", *auteurs[handle]}
    for t in fil["data"]["thread"]:
        interdits |= {t["author"]["rest_id"], t["text"], t["author"]["screen_name"],
                      t["author"]["name"]}
    for a in charger_fixture("anyapi_twitter_followers")["output"]["data"]:
        interdits |= {a["id"], a["username"], a["name"]}
    fichiers = [p for p in sortie.rglob("*") if p.is_file()]
    assert any(p.suffix == ".csv" for p in fichiers)
    for p in fichiers:
        texte = p.read_text(encoding="utf-8")
        for mot in interdits:
            assert mot not in texte, (p.name, mot)


# --- ligne de commande --------------------------------------------------------------------------

def test_main_construit_depuis_le_dossier_courant(tmp_path, monkeypatch):
    (tmp_path / "candidats.csv").write_text(
        "nom,parti,statut,handle,user_id,source_handle,handle_verifie,actif\n"
        "Alice,P,declare,HandleA,1,s,oui,oui\nBruno,Q,pressenti,,,s,non,non\n", encoding="utf-8")
    (tmp_path / "evenements.csv").write_text("date,handle,libelle\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "methode-changelog.md").write_text(
        "# Changelog\n\n- 1.0 — test — entrée du journal\n", encoding="utf-8")
    mesures_min(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert build.main(["--sortie", "site_out"]) == 0
    assert (tmp_path / "site_out" / "candidats" / "handlea.html").exists()
    assert "Bruno" in lire(tmp_path / "site_out" / "index.html")
    assert (tmp_path / "site_out" / "donnees" / "profils.csv").exists()
    assert "entrée du journal" in lire(tmp_path / "site_out" / "methode.html")


# --- candidats sans compte X et bandeau de démarrage ---------------------------------------------

def test_sans_compte_x_affiche_sans_objet(tmp_path):
    index = lire(construire(tmp_path, trois_fiches()) / "index.html")
    ligne = next(l for l in lignes_tableau(index, "candidats") if "pas de compte X" in l)
    assert "données insuffisantes" not in ligne
    assert ligne.count('class="pastille p-sans_objet"') == 4
    assert 'aria-label="sans objet : pas de compte X"' in ligne


def test_bandeau_demarrage_tant_que_presque_tout_est_insuffisant(tmp_path):
    from xshoot.site.build import date_premiers_indices
    assert date_premiers_indices() == date(2026, 12, 30)
    index = lire(construire(tmp_path, trois_fiches()) / "index.html")
    assert 'class="bandeau-demarrage"' in index
    assert "30 décembre 2026" in index and "10 décembre 2026" in index


def test_bandeau_disparait_quand_les_indices_sont_la(tmp_path):
    colorees = {f: "habituel" for f in ("abonnes", "engagement", "reponses", "geo")}
    index = lire(construire(tmp_path, [fiche(candidat("A", "aaa"), pastilles=colorees),
                                       fiche(candidat("B", "bbb"), pastilles=colorees)]) / "index.html")
    assert "bandeau-demarrage" not in index
