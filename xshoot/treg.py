"""Client HTTP du proxy de données Treg, avec plafond de dépense."""
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

TIMEOUT_S = 120.0
ATTENTE_RELANCE_S = 5

Transport = Callable[[urllib.request.Request, float], tuple[int, dict[str, str], bytes]]


@dataclass
class TregResponse:
    body: dict
    call_id: str
    cost_micro: int
    served_by: str | None


class TregError(Exception):
    def __init__(self, status: int, message: str = ""):
        super().__init__(message or f"Erreur Treg HTTP {status}")
        self.status = status


class BudgetEpuise(Exception):
    def __init__(self, cause: str):
        super().__init__(f"Budget Treg épuisé ({cause})")
        self.cause = cause


def jeton_treg() -> str:
    """Jeton depuis TREG_TOKEN, sinon depuis le fichier TREG_TOKEN_FILE."""
    jeton = os.environ.get("TREG_TOKEN")
    if jeton:
        return jeton.strip()
    chemin = Path(os.environ.get("TREG_TOKEN_FILE", "~/.config/xshoot/treg-token")).expanduser()
    if chemin.is_file():
        return chemin.read_text(encoding="utf-8").strip()
    raise RuntimeError(
        "Jeton Treg introuvable : définir la variable TREG_TOKEN ou créer le fichier "
        f"{chemin} (ou pointer TREG_TOKEN_FILE vers un fichier existant)."
    )


def _cout_micro(valeur: str | None) -> int:
    """En-tête X-Treg-Cost-Micro : nombre fini positif ou nul, arrondi au micro-dollar supérieur
    (mieux vaut surestimer la dépense que dépasser le plafond) ; 0 si absent ou illisible."""
    try:
        cout = float(valeur or 0)
    except ValueError:
        return 0
    if not math.isfinite(cout) or cout < 0:
        return 0
    return math.ceil(cout)


def _transport_urllib(req: urllib.request.Request, timeout: float):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers.items()), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


class TregClient:
    def __init__(self, token: str, max_spend_micro: int, base_url: str = "https://treg.to",
                 transport: Transport | None = None):
        self._token = token
        self.max_spend_micro = max_spend_micro
        self.base_url = base_url.rstrip("/")
        self._transport = transport or _transport_urllib
        self.spent_micro = 0
        self.appels = 0

    def _requete(self, endpoint_id, body, query, headers, cle) -> urllib.request.Request:
        url = f"{self.base_url}/call/{endpoint_id}"
        h = {"X-Treg-Token": self._token, "Idempotency-Key": cle, **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        elif query:
            url += "?" + urllib.parse.urlencode(query)
        return urllib.request.Request(url, data=data, headers=h, method="POST" if body is not None else "GET")

    def _envoyer(self, req):
        """Un envoi ; renvoie (status, headers, body) ou None en cas d'erreur réseau/timeout."""
        try:
            return self._transport(req, TIMEOUT_S)
        except (OSError, TimeoutError):
            return None

    def call(self, endpoint_id: str, *, body: dict | None = None, query: dict | None = None,
             headers: dict[str, str] | None = None, idempotency_key: str | None = None) -> TregResponse:
        if self.spent_micro >= self.max_spend_micro:
            raise BudgetEpuise("plafond")
        req = self._requete(endpoint_id, body, query, headers, idempotency_key or uuid.uuid4().hex)
        res = self._envoyer(req)
        if res is None or res[0] == 429 or res[0] >= 500:
            time.sleep(ATTENTE_RELANCE_S)
            res = self._envoyer(req)
            if res is None:
                raise TregError(0, "Treg injoignable (timeout ou erreur réseau)")
        status, hdrs, raw = res
        if status == 402:
            raise BudgetEpuise("solde")
        if status >= 400:
            raise TregError(status)
        hdrs = {k.lower(): v for k, v in hdrs.items()}
        try:
            corps = json.loads(raw) if raw else {}
        except ValueError:
            corps = {}
        if not isinstance(corps, dict):
            corps = {}
        cout = _cout_micro(hdrs.get("x-treg-cost-micro"))
        servi = hdrs.get("x-treg-served-by")
        if servi is None and isinstance(corps.get("_treg"), dict):
            servi = corps["_treg"].get("served_by")
        self.spent_micro += cout
        self.appels += 1
        return TregResponse(corps, hdrs.get("x-treg-call-id", ""), cout, servi)
