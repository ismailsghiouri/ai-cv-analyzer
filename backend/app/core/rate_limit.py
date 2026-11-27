"""Per-client-IP rate limiting with slowapi (in-memory storage, one process)."""

from collections.abc import Callable
from typing import TypeVar, cast

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

limiter = Limiter(key_func=get_remote_address)

_F = TypeVar("_F", bound=Callable[..., object])


def analyze_rate_limit(func: _F) -> _F:
    """Apply the `ANALYZE_RATE_LIMIT` setting to a route.

    The decorated route must take a `request: Request` parameter (slowapi requirement).
    """
    # slowapi types its decorator as a bare `Callable`; the wrapper keeps the signature.
    decorator = cast(Callable[[_F], _F], limiter.limit(lambda: get_settings().analyze_rate_limit))
    return decorator(func)
