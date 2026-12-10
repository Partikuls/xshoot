"""Stockage brut privé des réponses des fournisseurs (gzip, un fichier par jour).

Ces fichiers contiennent des données de citoyens : le dossier est ignoré par git et
n'est jamais publié ; il est envoyé vers un stockage privé.
"""
import gzip
import json
from datetime import date, datetime, timezone
from pathlib import Path


class RawStore:
    def __init__(self, dir: Path):
        self.dir = Path(dir)

    def ecrire(self, jour: date, endpoint_id: str, params: dict, body: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        ligne = json.dumps({"endpoint_id": endpoint_id, "params": params, "body": body,
                            "ecrit_le": datetime.now(timezone.utc).isoformat()},
                           ensure_ascii=False) + "\n"
        with gzip.open(self.dir / f"{jour.isoformat()}.jsonl.gz", "ab") as f:
            f.write(ligne.encode("utf-8"))
