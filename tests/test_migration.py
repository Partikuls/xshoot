import importlib.util
import shutil
from pathlib import Path

from xshoot.store import read_rows

RACINE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("migrer_collecte", RACINE / "scripts" / "migrer_collecte.py")
migrer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migrer)

RELEVES = ("horodatage_utc,date,nom,handle,user_id,nom_affiche,abonnes,abonnements,posts,certifie,fournisseur,call_id\n"
           "2026-12-08T10:00:00+00:00,2026-12-08,A B,ab,111,A,10,1,5,True,p,c1\n"
           "2026-12-09T10:00:00+00:00,2026-12-09,A B,ab,222,A,12,1,6,True,p,c2\n")
CANDS = ("nom,parti,statut,handle,source_handle,handle_verifie,actif\n"
         "A B,X,declare,ab,s,oui,oui\n"
         "C D,Y,declare,,aucun,non,non\n")


def _setup(tmp_path):
    (tmp_path / "collecte" / "donnees").mkdir(parents=True)
    (tmp_path / "collecte" / "candidats.csv").write_text(CANDS)
    (tmp_path / "collecte" / "donnees" / "releves.csv").write_text(RELEVES)


def test_migration_idempotente_et_user_id(tmp_path):
    _setup(tmp_path)
    migrer.migrer(tmp_path)
    assert len(read_rows(tmp_path / "mesures" / "profils.csv")) == 2
    migrer.migrer(tmp_path)
    assert len(read_rows(tmp_path / "mesures" / "profils.csv")) == 2
    cands = read_rows(tmp_path / "candidats.csv")
    assert cands[0]["user_id"] == "222"  # dernier relevé
    assert cands[1]["user_id"] == ""
    assert (tmp_path / "evenements.csv").read_text() == "date,handle,libelle\n"


def test_migration_ajoute_seulement_les_nouveaux_releves(tmp_path):
    _setup(tmp_path)
    migrer.migrer(tmp_path)
    with (tmp_path / "collecte" / "donnees" / "releves.csv").open("a") as f:
        f.write("2026-12-10T10:00:00+00:00,2026-12-10,A B,ab,222,A,14,1,7,True,p,c3\n")
    migrer.migrer(tmp_path)
    assert [r["date"] for r in read_rows(tmp_path / "mesures" / "profils.csv")] == \
        ["2026-12-08", "2026-12-09", "2026-12-10"]


def test_migration_ne_reecrit_pas_un_candidats_existant(tmp_path):
    _setup(tmp_path)
    existant = ("nom,parti,statut,handle,user_id,source_handle,handle_verifie,actif\n"
                "A B,X,declare,ab,999,s,oui,non\n")
    (tmp_path / "candidats.csv").write_text(existant)
    migrer.migrer(tmp_path)
    assert (tmp_path / "candidats.csv").read_text() == existant
    assert len(read_rows(tmp_path / "mesures" / "profils.csv")) == 2
