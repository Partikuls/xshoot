"""Reprise idempotente de collecte/ vers candidats.csv (créé une seule fois) et
mesures/profils.csv (ajout seul des relevés absents)."""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from xshoot.candidats import COLONNES as COLS_CANDIDATS  # noqa: E402
from xshoot.store import append_rows, existing_keys, read_rows  # noqa: E402

COLS_PROFILS = ["date", "handle", "user_id", "abonnes", "abonnements", "posts",
                "certifie", "fournisseur", "call_id", "horodatage_utc"]
CHANGELOG = ("# Changelog de la méthode\n\n"
             "- 1.0 — 2026-12-09 — méthode initiale\n")


def migrer(base: Path) -> None:
    base = Path(base)
    releves = read_rows(base / "collecte" / "donnees" / "releves.csv")

    # candidats.csv : créé depuis collecte s'il n'existe pas encore (jamais réécrit ensuite,
    # pour ne pas écraser des modifications manuelles), user_id du dernier relevé par handle
    cible = base / "candidats.csv"
    if not cible.exists():
        dernier: dict[str, tuple[str, str]] = {}
        for r in releves:
            if r["user_id"] and (r["handle"] not in dernier
                                 or r["horodatage_utc"] >= dernier[r["handle"]][0]):
                dernier[r["handle"]] = (r["horodatage_utc"], r["user_id"])
        lignes = []
        for c in read_rows(base / "collecte" / "candidats.csv"):
            h = c["handle"]
            c["user_id"] = dernier[h][1] if h in dernier else ""
            lignes.append({k: c.get(k, "") for k in COLS_CANDIDATS})
        append_rows(cible, COLS_CANDIDATS, lignes)

    # profils.csv : ajout seul des (date, handle) absents
    profils = base / "mesures" / "profils.csv"
    deja = existing_keys(profils, ("date", "handle"))
    nouveaux = []
    for r in sorted(releves, key=lambda r: r["horodatage_utc"]):
        cle = (r["date"], r["handle"])
        if cle in deja:
            continue
        deja.add(cle)
        nouveaux.append({k: r[k] for k in COLS_PROFILS})
    append_rows(profils, COLS_PROFILS, nouveaux)

    ev = base / "evenements.csv"
    if not ev.exists():
        append_rows(ev, ["date", "handle", "libelle"], [])
    log = base / "docs" / "methode-changelog.md"
    if not log.exists():
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(CHANGELOG, encoding="utf-8")


if __name__ == "__main__":
    migrer(RACINE)
