"""Étapes de collecte quotidienne."""
from dataclasses import dataclass, field


@dataclass
class RapportEtape:
    etape: str
    ok: int = 0
    echecs: int = 0
    erreurs: list[str] = field(default_factory=list)


def entier_positif(valeur) -> int | None:
    """Compteur lu chez un fournisseur : entier positif ou nul (int, flottant entier ou chaîne de
    chiffres) ; None si la valeur est absente ou illisible."""
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    if isinstance(valeur, int):
        return valeur if valeur >= 0 else None
    if isinstance(valeur, str) and valeur.strip().isdigit():
        return int(valeur)
    return None
