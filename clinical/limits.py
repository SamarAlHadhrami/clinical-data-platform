"""Request limits and security headers. Kept in memory, because one server process owns one dataset."""
import json
import secrets
import time
from collections import OrderedDict, deque
from dataclasses import dataclass

COOKIE = "cohortlens_session"
MAX_BODY = 16_384
MAX_TRACKED = 20_000
HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
    b"cross-origin-opener-policy": b"same-origin",
}


@dataclass(frozen=True)
class Limits:
    """How many counting requests are allowed. One session is one browser cookie."""
    session_per_minute: int = 40
    session_per_day: int = 400
    address_per_minute: int = 120
    everyone_per_minute: int = 600
    reads_per_minute: int = 600  # other API calls, by address


class Window:
    """Counts events per key over a sliding time window."""

    def __init__(self, seconds: int, allowed: int):
        self.seconds, self.allowed = seconds, allowed
        self.events: OrderedDict[str, deque[float]] = OrderedDict()

    def wait(self, key: str, now: float) -> int:
        """Seconds until this key may try again. Zero means now."""
        times = self.events.setdefault(key, deque())
        self.events.move_to_end(key)
        while len(self.events) > MAX_TRACKED:
            self.events.popitem(last=False)
        while times and times[0] <= now - self.seconds:
            times.popleft()
        return 0 if len(times) < self.allowed else max(1, int(times[0] + self.seconds - now) + 1)

    def add(self, key: str, now: float) -> None:
        self.events[key].append(now)


class Protection:
    """ASGI middleware: session cookie, rate limits, body size and headers.

    Dropping the cookie starts a new session, so the limits by address and for everyone together still apply.
    """

    def __init__(self, app, limits: Limits = Limits(), behind_proxy: bool = False, clock=time.monotonic):
        self.app, self.behind_proxy, self.clock = app, behind_proxy, clock
        self.sessions: OrderedDict[str, None] = OrderedDict()
        self.counting = [("session", Window(60, limits.session_per_minute)), ("session", Window(86_400, limits.session_per_day)),
                         ("address", Window(60, limits.address_per_minute)), ("everyone", Window(60, limits.everyone_per_minute))]
        self.reading = [("address", Window(60, limits.reads_per_minute))]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        is_api = scope["path"].startswith("/api/")
        session, new_session = self._session(headers) if is_api else ("", False)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                extra = dict(HEADERS)
                if is_api:
                    extra[b"cache-control"] = b"no-store"
                if self.behind_proxy:
                    extra[b"strict-transport-security"] = b"max-age=31536000"
                if new_session:
                    secure = "; Secure" if self.behind_proxy else ""
                    extra[b"set-cookie"] = f"{COOKIE}={session}; Path=/api; HttpOnly; SameSite=Strict; Max-Age=86400{secure}".encode()
                message = {**message, "headers": [*message["headers"], *extra.items()]}
            await send(message)

        if is_api and scope["path"] != "/api/health":
            keys = {"session": session, "address": self._address(scope, headers), "everyone": "all"}
            windows = self.counting if scope["method"] == "POST" else self.reading
            now = self.clock()
            if wait := max(window.wait(keys[kind], now) for kind, window in windows):
                return await _reply(send_with_headers, 429, f"Too many questions. Try again in {wait} seconds.", wait)
            for kind, window in windows:
                window.add(keys[kind], now)
        if scope["method"] == "POST":
            body = await _read_body(receive)
            if body is None:
                return await _reply(send_with_headers, 413, "The question is too long.")
            receive = _replay(body, receive)
        await self.app(scope, receive, send_with_headers)

    def _session(self, headers) -> tuple[str, bool]:
        for part in headers.get(b"cookie", b"").decode("latin-1").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and value in self.sessions:
                self.sessions.move_to_end(value)
                return value, False
        token = secrets.token_urlsafe(24)
        self.sessions[token] = None
        while len(self.sessions) > MAX_TRACKED:
            self.sessions.popitem(last=False)
        return token, True

    def _address(self, scope, headers) -> str:
        # Only trusted behind the host's own proxy. A caller can fake it, so there is also a limit for everyone.
        if self.behind_proxy:
            forwarded = headers.get(b"cf-connecting-ip") or headers.get(b"x-forwarded-for", b"").split(b",")[0]
            if forwarded.strip():
                return forwarded.strip().decode("latin-1")[:64]
        return (scope.get("client") or ("unknown",))[0]


async def _read_body(receive) -> bytes | None:
    body, more = b"", True
    while more:
        message = await receive()
        if message["type"] == "http.disconnect":
            return b""
        body += message.get("body", b"")
        more = message.get("more_body", False)
        if len(body) > MAX_BODY:
            return None
    return body


def _replay(body: bytes, receive):
    sent = False

    async def again():
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}
    return again


async def _reply(send, status: int, message: str, retry_after: int = 0) -> None:
    headers = [(b"content-type", b"application/json")]
    if retry_after:
        headers.append((b"retry-after", str(retry_after).encode()))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": json.dumps({"detail": message}).encode()})
