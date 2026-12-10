import pytest

from tests.fake_treg import FakeTransport, FakeTreg, charger_fixture
from xshoot.treg import BudgetEpuise, TregClient, TregError, TregResponse, jeton_treg


def test_post_json_and_cost_tracking():
    t = FakeTransport([(200, {"X-Treg-Cost-Micro": "190", "X-Treg-Call-Id": "c1"}, b'{"output":{}}')])
    c = TregClient("tok", 1000, transport=t)
    r = c.call("treg.x.user.profile", body={"username": "x"})
    assert t.requests[0].get_method() == "POST"
    assert t.requests[0].full_url == "https://treg.to/call/treg.x.user.profile"
    assert t.requests[0].get_header("X-treg-token") == "tok"
    assert (r.call_id, r.cost_micro, c.spent_micro, c.appels) == ("c1", 190, 190, 1)


def test_budget_exhausted_before_call():
    c = TregClient("tok", 100, transport=FakeTransport([(200, {"X-Treg-Cost-Micro": "150"}, b"{}")]))
    c.call("a", query={})
    with pytest.raises(BudgetEpuise) as e:
        c.call("a", query={})
    assert e.value.cause == "plafond"


def test_402_is_budget_and_4xx_not_retried():
    t = FakeTransport([(422, {}, b"{}")])
    with pytest.raises(TregError) as e:
        TregClient("tok", 10**6, transport=t).call("a", query={})
    assert e.value.status == 422
    assert len(t.requests) == 1
    with pytest.raises(BudgetEpuise) as e:
        TregClient("tok", 10**6, transport=FakeTransport([(402, {}, b"{}")])).call("a", query={})
    assert e.value.cause == "solde"


def test_5xx_retried_once_with_same_idempotency_key(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    t = FakeTransport([(503, {}, b"{}"), (200, {}, b"{}")])
    TregClient("tok", 10**6, transport=t).call("a", query={"k": "v"})
    k = [r.get_header("Idempotency-key") for r in t.requests]
    assert len(k) == 2 and k[0] == k[1] and k[0]
    assert t.requests[0].full_url == "https://treg.to/call/a?k=v"


def test_5xx_twice_raises_and_timeout_retried(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    t = FakeTransport([(500, {}, b"{}"), (429, {}, b"{}")])
    with pytest.raises(TregError) as e:
        TregClient("tok", 10**6, transport=t).call("a", query={})
    assert e.value.status == 429 and len(t.requests) == 2
    t = FakeTransport([TimeoutError(), (200, {"X-Treg-Cost-Micro": "5"}, b"{}")])
    r = TregClient("tok", 10**6, transport=t).call("a", query={}, idempotency_key="K")
    assert r.cost_micro == 5 and [q.get_header("Idempotency-key") for q in t.requests] == ["K", "K"]


def test_served_by_header_body_fallback_and_non_json():
    t = FakeTransport([
        (200, {"X-Treg-Served-By": "p1"}, b"{}"),
        (200, {}, b'{"_treg": {"served_by": "p2"}}'),
        (200, {}, b"not json"),
    ])
    c = TregClient("tok", 10**6, transport=t)
    assert c.call("a", query={}).served_by == "p1"
    assert c.call("a", query={}).served_by == "p2"
    r = c.call("a", query={})
    assert (r.body, r.served_by, r.cost_micro) == ({}, None, 0)


def test_extra_headers_sent():
    t = FakeTransport([(200, {}, b"{}")])
    TregClient("tok", 10**6, transport=t).call("a", body={"x": 1}, headers={"X-Foo": "bar"})
    assert t.requests[0].get_header("X-foo") == "bar"
    assert t.requests[0].data == b'{"x": 1}'


def test_jeton_env_then_file(monkeypatch, tmp_path):
    f = tmp_path / "tok"
    f.write_text("fromfile\n")
    monkeypatch.setenv("TREG_TOKEN_FILE", str(f))
    monkeypatch.delenv("TREG_TOKEN", raising=False)
    assert jeton_treg() == "fromfile"
    monkeypatch.setenv("TREG_TOKEN", "fromenv")
    assert jeton_treg() == "fromenv"
    monkeypatch.delenv("TREG_TOKEN")
    monkeypatch.setenv("TREG_TOKEN_FILE", str(tmp_path / "absent"))
    with pytest.raises(RuntimeError, match="TREG_TOKEN"):
        jeton_treg()


def test_fake_treg_routes_budget_and_calls():
    ok = TregResponse({"output": 1}, "c", 60, "p")
    f = FakeTreg({"a": lambda body, query: ok, "b": lambda body, query: TregError(500)}, max_spend_micro=100)
    assert f.call("a", body={"x": 1}).body == {"output": 1}
    with pytest.raises(TregError):
        f.call("b", query={"q": 1})
    f.call("a")
    assert (f.spent_micro, f.appels) == (120, 2)
    with pytest.raises(BudgetEpuise) as e:
        f.call("a")
    assert e.value.cause == "plafond"
    assert f.calls[0] == ("a", {"body": {"x": 1}, "query": None, "headers": None, "idempotency_key": None})


def test_charger_fixture():
    assert isinstance(charger_fixture("treg_x_user_profile"), dict)


@pytest.mark.parametrize("entete, attendu", [
    ("190", 190), ("12.5", 13), ("12.0", 12), (" 7 ", 7), ("0.01", 1),   # décimal : arrondi au-dessus
    ("abc", 0), ("", 0), ("-", 0), ("-5", 0), ("nan", 0), ("inf", 0),   # absent ou illisible : 0
])
def test_cout_decimal_arrondi_au_superieur_illisible_zero(entete, attendu):
    t = FakeTransport([(200, {"X-Treg-Cost-Micro": entete}, b"{}")])
    c = TregClient("tok", 1000, transport=t)
    assert c.call("a", query={}).cost_micro == attendu and c.spent_micro == attendu
    assert c.appels == 1
