"""Stockage CSV en ajout seul."""
import csv
from pathlib import Path
from typing import Iterable


def append_rows(path: Path, columns: list[str], rows: Iterable[dict]) -> int:
    rows = list(rows)
    for row in rows:
        inconnues = set(row) - set(columns)
        if inconnues:
            raise ValueError(f"colonne(s) inconnue(s) : {sorted(inconnues)}")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    nouveau = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        if nouveau:
            w.writeheader()
        for row in rows:
            w.writerow({c: row.get(c, "") for c in columns})
    return len(rows)


def read_rows(path: Path) -> list[dict[str, str]]:
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def existing_keys(path: Path, key_cols: tuple[str, ...]) -> set[tuple[str, ...]]:
    return {tuple(r[c] for c in key_cols) for r in read_rows(path)}
