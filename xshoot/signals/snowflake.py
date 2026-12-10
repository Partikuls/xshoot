"""Date de création d'un compte X déduite de son identifiant (snowflake)."""
from datetime import UTC, datetime

_EPOCH_TWITTER_MS = 1288834974657


def date_creation_depuis_id(user_id: str) -> datetime | None:
    """None pour les comptes « anciens » (id < 2**40, antérieurs aux snowflakes)."""
    n = int(user_id)
    if n < 2**40:
        return None
    return datetime.fromtimestamp(((n >> 22) + _EPOCH_TWITTER_MS) / 1000, UTC)
