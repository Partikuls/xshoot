"""Relevé quotidien : enchaîne les étapes de collecte dans l'ordre de priorité du budget."""
import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from xshoot import METHODE_VERSION
from xshoot.candidats import charger_candidats
from xshoot.collect import RapportEtape
from xshoot.collect.geo import collecter_geo_abonnes, collecter_geo_reponses
from xshoot.collect.posts import collecter_posts
from xshoot.collect.profils import collecter_profils
from xshoot.collect.reponses import collecter_reponses
from xshoot.config import BRUT_DIR, MAX_SPEND_MICRO, MESURES_DIR
from xshoot.rawstore import RawStore
from xshoot.store import append_rows
from xshoot.treg import BudgetEpuise, TregClient, jeton_treg

JOURNAL_COLONNES = ["date", "etape", "ok", "echecs", "statut", "appels", "cout_micro",
                    "methode_version"]
ETAPES_QUOTIDIENNES = ["profils", "posts", "reponses", "geo_reponses", "geo_abonnes"]


class RapportsJour(list):
    """Liste de RapportEtape, avec la cause du BudgetEpuise éventuel ("plafond" | "solde")."""

    cause_budget: str | None = None


def _journaliser(mesures_dir: Path, jour: date, rapport: RapportEtape, statut: str,
                 appels: int, cout_micro: int) -> None:
    append_rows(Path(mesures_dir) / "journal.csv", JOURNAL_COLONNES, [{
        "date": jour.isoformat(), "etape": rapport.etape, "ok": rapport.ok,
        "echecs": rapport.echecs, "statut": statut, "appels": appels,
        "cout_micro": cout_micro, "methode_version": METHODE_VERSION,
    }])


def executer_etapes(client, etapes: list, jour: date, mesures_dir: Path) -> RapportsJour:
    """Exécute `etapes` (liste de (nom, fonction sans argument -> RapportEtape)) dans l'ordre.

    Chaque étape est journalisée ; dès qu'un BudgetEpuise survient, l'étape en cours et
    toutes les suivantes sont journalisées « budget_epuise » sans être exécutées.
    """
    rapports = RapportsJour()
    for nom, fonction in etapes:
        if rapports.cause_budget is not None:
            rapport = RapportEtape(nom)
            _journaliser(mesures_dir, jour, rapport, "budget_epuise", 0, 0)
            rapports.append(rapport)
            continue
        appels0, cout0 = client.appels, client.spent_micro
        try:
            rapport = fonction()
            statut = "ok" if rapport.echecs == 0 else "partiel"
        except BudgetEpuise as e:
            rapports.cause_budget = e.cause
            rapport = RapportEtape(nom)
            statut = "budget_epuise"
        _journaliser(mesures_dir, jour, rapport, statut,
                     client.appels - appels0, client.spent_micro - cout0)
        rapports.append(rapport)
    return rapports


def executer_jour(client, candidats, jour: date, mesures_dir: Path, raw: RawStore,
                  maintenant: datetime) -> RapportsJour:
    contexte: dict = {}

    def profils():
        return collecter_profils(client, candidats, jour, mesures_dir, maintenant)

    def posts():
        rapport, contexte["posts"] = collecter_posts(client, candidats, jour, mesures_dir)
        return rapport

    def reponses():
        rapport, contexte["auteurs"] = collecter_reponses(
            client, contexte["posts"], jour, mesures_dir, raw)
        return rapport

    def geo_reponses():
        return collecter_geo_reponses(client, contexte["auteurs"], jour, mesures_dir, raw)

    def geo_abonnes():
        return collecter_geo_abonnes(client, candidats, jour, mesures_dir, raw)

    fonctions = [profils, posts, reponses, geo_reponses, geo_abonnes]
    return executer_etapes(client, list(zip(ETAPES_QUOTIDIENNES, fonctions)), jour, mesures_dir)


MAX_ERREURS_AFFICHEES = 20


def resume_etape(r: RapportEtape) -> list[str]:
    """Ligne de synthèse puis erreurs (handles et statuts seulement), 20 au plus."""
    lignes = [f"{r.etape} : {r.ok} ok, {r.echecs} échec(s)"]
    lignes += [f"  - {e}" for e in r.erreurs[:MAX_ERREURS_AFFICHEES]]
    if len(r.erreurs) > MAX_ERREURS_AFFICHEES:
        lignes.append(f"  … {len(r.erreurs) - MAX_ERREURS_AFFICHEES} autres")
    return lignes


def resume(rapports: RapportsJour) -> str:
    lignes = [ligne for r in rapports for ligne in resume_etape(r)]
    if rapports.cause_budget:
        lignes.append(f"budget épuisé ({rapports.cause_budget})")
    return "\n".join(lignes)


def code_retour(rapports: RapportsJour) -> int:
    if rapports.cause_budget == "solde":
        return 2
    profils = rapports[0] if rapports else None
    if profils is not None and profils.etape == "profils" and profils.ok == 0 \
            and profils.echecs > 0:
        return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m xshoot.run_daily")
    parser.add_argument("--jour", type=date.fromisoformat, default=None,
                        help="jour UTC AAAA-MM-JJ (défaut : aujourd'hui)")
    args = parser.parse_args(argv)
    maintenant = datetime.now(timezone.utc)
    jour = args.jour or maintenant.date()
    candidats = charger_candidats(Path("candidats.csv"))
    client = TregClient(jeton_treg(), MAX_SPEND_MICRO)
    rapports = executer_jour(client, candidats, jour, MESURES_DIR, RawStore(BRUT_DIR), maintenant)
    print(f"Relevé du {jour.isoformat()}\n{resume(rapports)}")
    print(f"Appels : {client.appels}, coût : {client.spent_micro / 1_000_000:.4f} $")
    return code_retour(rapports)


if __name__ == "__main__":
    sys.exit(main())
