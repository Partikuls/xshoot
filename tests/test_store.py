import pytest

from xshoot.store import append_rows, existing_keys


def test_append_creates_header_then_appends(tmp_path):
    p = tmp_path / "m.csv"
    assert append_rows(p, ["a", "b"], [{"a": "1", "b": "2"}]) == 1
    assert append_rows(p, ["a", "b"], [{"a": "3", "b": "4"}]) == 1
    assert p.read_text() == "a,b\n1,2\n3,4\n"
    assert existing_keys(p, ("a",)) == {("1",), ("3",)}


def test_append_rejects_unknown_column(tmp_path):
    with pytest.raises(ValueError):
        append_rows(tmp_path / "m.csv", ["a"], [{"a": "1", "z": "2"}])
