"""Checks for app/door.py: other websites can't use RE Bench through a browser. Needs an empty /data, no network and no model:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777 --tmpfs /tmp:mode=1777 -v <repo>/app:/app:ro \\
  -v <repo>/bench:/b:ro rebench:latest python3 /b/test_door.py"""
import asyncio
import os
import sys

sys.path.insert(0, "/app")
os.environ["REBENCH_HOSTS"] = " bench.example.com, Other.Example.org "
import httpx  # noqa: E402

import db  # noqa: E402  (needs an empty /data)
import door  # noqa: E402
import main  # noqa: E402

bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:400]}"))


async def ask(method, path, host, **headers):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://x") as c:
        kw = {"json": {"name": "made"}} if method == "POST" and path == "/api/projects" else {}
        return await c.request(method, path, headers={"Host": host, **{k.replace("_", "-"): v for k, v in headers.items()}}, **kw)


go = lambda *a, **k: asyncio.run(ask(*a, **k))
made = lambda: len(db.q("SELECT id FROM projects"))

for host in ("192.168.1.10:8095", "127.0.0.1", "localhost:8095", "[::1]:8000", "[fd00::1]", "server:8095", "SERVER.local:8095", "server.fritz.box",
             "server.tail1234.ts.net", "server.home.arpa.", "bench.example.com", "other.example.org:8443"):
    r = go("GET", "/", host)
    check(f"opens at {host}", r.status_code == 200 and "core.js" in r.text, (r.status_code, r.text[:200]))
for host in ("evil.com", "evil.com:8095", "192.168.1.10.evil.com:8095", "local.evil.com", "evil.com.", "fritz.box.evil.com", "example.com", "", "a b", "evil.com:80:8095", "xts.net"):
    r = go("GET", "/api/home", host)
    check(f"a name from outside gets nothing: {host or '(none)'}", r.status_code == 403 and "REBENCH_HOSTS" in r.text, (r.status_code, r.text[:200]))

here = "192.168.1.10:8095"
r = go("POST", "/api/projects", here, Origin="http://" + here, Sec_Fetch_Site="same-origin")
check("its own page may change something", r.status_code == 200 and made() == 1, (r.status_code, r.text[:200]))
r = go("POST", "/api/projects", here)
check("a program may too (it sends no Origin)", r.status_code == 200 and made() == 2, (r.status_code, r.text[:200]))
r = go("POST", "/api/projects", here, Origin="https://bench.example.com")
check("behind a proxy with a name of its own", r.status_code == 200 and made() == 3, (r.status_code, r.text[:200]))
pid = db.one("SELECT max(id) m FROM projects")["m"]
for what, h in {"another website": {"Origin": "https://evil.com"}, "a sealed-off page": {"Origin": "null"}, "the same address, another port": {"Origin": "http://192.168.1.10:3000"},
                "a website whose browser only says it is another site": {"Sec_Fetch_Site": "cross-site"}, "a neighbour on the same site": {"Sec_Fetch_Site": "same-site"},
                "a name that only begins like ours": {"Origin": "http://192.168.1.10:8095.evil.com"}, "nonsense": {"Origin": "http://"}}.items():
    rs = [go(m, p, here, **h) for m, p in (("POST", "/api/projects"), ("POST", f"/api/projects/{pid}/trash"), ("DELETE", f"/api/projects/{pid}"), ("PUT", "/api/alerts"))]
    check(f"{what} can't change anything", all(r.status_code == 403 for r in rs) and made() == 3 and not db.one("SELECT trashed FROM projects WHERE id=?", pid)["trashed"], [(r.status_code, r.text[:80]) for r in rs])
r = go("GET", "/api/home", here, Origin="https://evil.com")
check("no permission for other websites to read an answer", not [k for k in r.headers if k.lower().startswith("access-control")], dict(r.headers))
check("nothing set: only home addresses", (setattr(door, "NAMES", set()), door.refused("GET", "bench.example.com"))[1] is not None and door.refused("GET", here) is None)

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
