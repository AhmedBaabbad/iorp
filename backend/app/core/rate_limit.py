from collections import defaultdict, deque
from time import monotonic

from ipaddress import ip_address, ip_network

from fastapi import Request

from app.core.config import settings

_attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)


class RateLimitExceeded(RuntimeError):
    def __init__(self, retry_after_seconds: int, message: str = "Too many requests.") -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class LoginRateLimitError(RateLimitExceeded):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(retry_after_seconds, "Too many login attempts.")


def _trusted_networks() -> list:
    """IORP_TRUSTED_PROXY_IPS: addresses, CIDR ranges or exact peer names of our own proxies (e.g. Traefik's and the
    web container's networks). "*" is never honoured: trusting everyone would let any client choose its address."""
    trusted = []
    for value in settings.trusted_proxy_ips.split(","):
        value = value.strip()
        if not value or value == "*":
            continue
        try:
            trusted.append(ip_network(value, strict=False))
        except ValueError:
            trusted.append(value)  # an exact peer name (e.g. a test client)
    return trusted


def _is_trusted(host: str, trusted: list) -> bool:
    try:
        address = ip_address(host)
    except ValueError:
        address = None
    return any(entry == host if isinstance(entry, str) else (address is not None and address in entry) for entry in trusted)


def get_client_ip(request: Request) -> str:
    """The client's address. Behind a chain of our proxies (Traefik → web → API) walk X-Forwarded-For from the right,
    skipping our proxies, and stop at the first hop that is not ours: entries further left may be forged by the
    client. Without a trusted direct peer the header is ignored."""
    direct_host = request.client.host if request.client else "unknown"
    networks = _trusted_networks()
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded or not _is_trusted(direct_host, networks):
        return direct_host
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    for hop in reversed(hops):
        if not _is_trusted(hop, networks):
            return hop
    return hops[0] if hops else direct_host


def _count(key: tuple[str, str], limit: int, window_seconds: float) -> int | None:
    """Count one attempt under `key` in the window; the seconds to wait if the limit is already reached, else None."""
    now = monotonic()
    attempts = _attempts[key]
    while attempts and attempts[0] <= now - window_seconds:
        attempts.popleft()
    if len(attempts) >= limit:
        return max(1, int(window_seconds - (now - attempts[0]) + 0.999))
    attempts.append(now)
    return None


def check_rate_limit(request: Request, scope: str, *, limit: int = 5, window_seconds: float = 60) -> None:
    retry_after = _count((scope, get_client_ip(request)), limit, window_seconds)
    if retry_after is not None:
        raise LoginRateLimitError(retry_after)


def check_rate_limit_for(scope: str, key: str, *, limit: int, window_seconds: float) -> None:
    """The same limiter and window keyed explicitly, e.g. by user (AI-001 spec §7.2): users behind one NAT share an
    address, and one user may change address, so a per-user limit must not key on the client address."""
    retry_after = _count((scope, key), limit, window_seconds)
    if retry_after is not None:
        raise RateLimitExceeded(retry_after)
