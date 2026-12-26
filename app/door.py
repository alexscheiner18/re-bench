"""The door: who may talk to RE Bench.

There is no login, so whoever can open the page may use it. What must not happen is that a website from somewhere else gets in
through the browser of somebody who may. Browsers send requests for every page that is open, so there are two ways, and both are
closed here:
- The website sends a request to this server's address. The browser says where it comes from (Origin, Sec-Fetch-Site), so what
  changes something is only taken from RE Bench's own pages, or from programs, which send neither.
- The website points a name of its own at this server's address (DNS rebinding) and counts as the same site from then on. The
  request still carries that name (Host), so only addresses and names of a home network are taken, and those in REBENCH_HOSTS."""
import os
import re

from starlette.responses import PlainTextResponse

NAMES = {h.strip().lower() for h in os.environ.get("REBENCH_HOSTS", "").split(",") if h.strip()}
HOME = re.compile(r"\[[0-9a-f:.]+\]|\d{1,3}(?:\.\d{1,3}){3}|[a-z0-9_-]+"       # an address, or a name without a dot
                  r"|[a-z0-9._-]+\.(?:local|localhost|localdomain|lan|home|internal|intranet|home\.arpa|fritz\.box|ts\.net)")


def _name(host: str) -> str:
    """'server.local:8095' -> 'server.local'"""
    return re.sub(r":\d+$", "", host.strip().lower()).rstrip(".")


def refused(method: str, host: str, origin: str | None = None, site: str | None = None) -> str | None:
    """Why a request isn't taken, or None."""
    if _name(host) not in NAMES and not HOME.fullmatch(_name(host)):
        return (f"RE Bench doesn't know the address '{_name(host)[:100]}'. If it is yours, add it to REBENCH_HOSTS in .env on the "
                "server, then run: docker compose up -d")
    if method in ("GET", "HEAD", "OPTIONS"):
        return None                                     # changes nothing, and another website can't read the answer
    if origin is not None:
        where = origin.lower().partition("://")[2]      # empty for "null", which is what sealed-off pages send
        own = where and (where == host.strip().lower() or _name(where) in NAMES)     # a proxy may put its own Host in
    else:
        own = site in (None, "same-origin", "none")
    return None if own else "Another website tried to change something here. RE Bench only takes that from its own pages."


class Door:
    """In front of every request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            h = {k: v.decode("latin1") for k, v in scope["headers"] if k in (b"host", b"origin", b"sec-fetch-site")}
            why = refused(scope["method"], h.get(b"host", ""), h.get(b"origin"), h.get(b"sec-fetch-site"))
            if why:
                return await PlainTextResponse(why + "\n", 403)(scope, receive, send)
        await self.app(scope, receive, send)
