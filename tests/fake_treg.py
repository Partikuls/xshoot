"""Doublures de test pour le client Treg."""
import json
import urllib.request
from pathlib import Path
from typing import Callable

from xshoot.treg import BudgetEpuise, TregResponse

FIXTURES = Path(__file__).parent / "fixtures"


def charger_fixture(nom: str) -> dict:
    return json.loads((FIXTURES / f"{nom}.json").read_text(encoding="utf-8"))


class FakeTransport:
    """Transport injecté dans TregClient : rejoue les réponses en file, mémorise les requêtes.
    Un élément qui est une Exception est levé."""

    def __init__(self, reponses: list):
        self._reponses = list(reponses)
        self.requests: list[urllib.request.Request] = []

    def __call__(self, req, timeout):
        self.requests.append(req)
        r = self._reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeTreg:
    def __init__(self, routes: dict[str, Callable[[dict | None, dict | None], TregResponse | Exception]],
                 max_spend_micro: int):
        self.routes = routes
        self.max_spend_micro = max_spend_micro
        self.spent_micro = 0
        self.appels = 0
        self.calls: list[tuple[str, dict]] = []

    def call(self, endpoint_id: str, *, body: dict | None = None, query: dict | None = None,
             headers: dict[str, str] | None = None, idempotency_key: str | None = None) -> TregResponse:
        if self.spent_micro >= self.max_spend_micro:
            raise BudgetEpuise("plafond")
        self.calls.append((endpoint_id, {"body": body, "query": query, "headers": headers,
                                         "idempotency_key": idempotency_key}))
        r = self.routes[endpoint_id](body, query)
        if isinstance(r, Exception):
            raise r
        self.spent_micro += r.cost_micro
        self.appels += 1
        return r
