from dataclasses import dataclass
from pathlib import Path

from xshoot.store import read_rows

COLONNES = ["nom", "parti", "statut", "handle", "user_id",
            "source_handle", "handle_verifie", "actif"]


@dataclass(frozen=True)
class Candidat:
    nom: str
    parti: str
    statut: str  # "declare" | "pressenti" | "non_retenu"
    handle: str
    user_id: str
    source_handle: str
    handle_verifie: str
    actif: bool


def charger_candidats(path: Path) -> list[Candidat]:
    return [
        Candidat(
            nom=r["nom"], parti=r["parti"], statut=r["statut"],
            handle=r["handle"], user_id=r.get("user_id", ""),
            source_handle=r["source_handle"], handle_verifie=r["handle_verifie"],
            actif=r["actif"].strip().lower() == "oui",
        )
        for r in read_rows(path)
    ]
