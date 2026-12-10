from xshoot.candidats import charger_candidats


def test_charger_candidats(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("nom,parti,statut,handle,user_id,source_handle,handle_verifie,actif\n"
                 "Selma Labib,NPA,declare,SelmaLabib,1430892182190235651,x,oui,oui\n"
                 "Benoît Mathieu,SE,declare,,,aucun,non,non\n")
    c = charger_candidats(p)
    assert [x.handle for x in c] == ["SelmaLabib", ""]
    assert c[0].actif is True and c[1].actif is False
