"""Checks for the self-checks: what counts as a problem, when it counts, and that each one is announced once. And the check
before a model is loaded: does it fit? Works with made-up readings, so it needs no network, model or server:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /tmp:mode=1777 -v <repo>/app:/app:ro \\
  -v <repo>/bench:/b:ro -w /app rebench:latest python3 /b/test_selfcheck.py"""
import asyncio
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app")

import httpx  # noqa: E402

import agent  # noqa: E402
import db  # noqa: E402
import notify  # noqa: E402
import selfcheck as sc  # noqa: E402
import vm  # noqa: E402

failed, REAL = 0, {k: getattr(sc, k) for k in ("OWN", "LIMITS", "SETTINGS", "PROC")}
FAKE = Path("/tmp/fake")
G = 2 ** 30


def check(name, cond, extra=""):
    global failed
    print(("PASS " if cond else "FAIL ") + name + (f"  <{str(extra)[:600]}>" if not cond else ""), flush=True)
    failed += not cond


def put(path: Path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(text) + "\n")


class Clock:
    """selfcheck's clock, moved by hand."""
    def __init__(self):
        self.t = time.time()

    def time(self):
        return self.t


clock = sc.time = Clock()
Usage = collections.namedtuple("Usage", "total used free")


def own(mb, cache=50, limit=1024):
    put(sc.OWN / "memory.current", (mb + cache) * 2 ** 20)
    put(sc.OWN / "memory.max", "max" if limit is None else limit * 2 ** 20)
    put(sc.OWN / "memory.stat", f"anon 1\nactive_file {(cache - 10) * 2 ** 20}\ninactive_file {8 * 2 ** 20}\nslab_reclaimable {2 * 2 ** 20}")


def ollama(high, top, file="MemoryHigh=30G\nMemoryMax=32G"):
    put(sc.LIMITS / "memory.high", high), put(sc.LIMITS / "memory.max", top)
    put(sc.SETTINGS, "# comment\n[Service]\n" + file + '\nCPUQuota=1200%\nEnvironment="A=1"')


def server(left=27, swap_free=.03, waiting=0.0):
    put(sc.PROC / "meminfo", f"MemTotal:       47679884 kB\nMemFree:  1000 kB\nMemAvailable:   {int(left * 1e9 / 1024)} kB\nActive(anon): 5 kB\nSwapTotal:  6291448 kB\nSwapFree:  {int(6291448 * swap_free)} kB")
    put(sc.PROC / "pressure/memory", f"some avg10=0.00 avg60=0.00 avg300={waiting:.2f} total=1\nfull avg10=99.00 avg60=99.00 avg300=99.00 total=1")


def limit_hits(n, waiting):
    """Ollama ran into its own limit n times so far, and waited for this share of the last 5 minutes"""
    put(sc.LIMITS / "memory.events", f"low 0\nhigh {n}\nmax 0\noom 0\noom_kill 0")
    put(sc.LIMITS / "memory.pressure", f"some avg10=0.00 avg60=0.00 avg300={waiting:.2f} total=1\nfull avg10=99.00 avg60=99.00 avg300=99.00 total=1")


def disk(free):
    sc.shutil = type("S", (), {"disk_usage": staticmethod(lambda p: Usage(501e9, 501e9 - free * 1e9, free * 1e9))})


def all_fine():
    own(83), ollama(30 * G, 32 * G), server(), disk(193)


def looks(seconds):
    for _ in range(0, seconds, sc.EVERY):
        clock.t += sc.EVERY
        r = sc.look()
    return {c["kind"]: c for c in r["checks"]}


sc.OWN, sc.LIMITS, sc.SETTINGS, sc.PROC = FAKE / "own", FAKE / "limits", FAKE / "settings/50-rebench.conf", FAKE / "proc"
all_fine()

# ---------------------------------------------------------------- what counts as a problem
s, t, _ = sc.own_memory(False)
check("own memory: files kept in memory don't count", s == "ok" and "83 of the 1,024 MB" in t, t)
own(870)
s, t, h = sc.own_memory(False)
check("own memory: 85% is a problem, and it says what helps", s == "bad" and "870 of the 1,024" in t and "`docker restart rebench`" in h, (t, h))
own(780)
check("own memory: 76% is no problem yet, but not over either once it was one", (sc.own_memory(False)[0], sc.own_memory(True)[0]) == ("ok", "bad"))
own(83, limit=None)
check("own memory: without a limit there's nothing to check", sc.own_memory(False)[0] == "none")
all_fine()

s, t, _ = sc.ollama_limits(False)
check("Ollama: the limits of the file", s == "ok" and "30 GB, with a hard stop at 32 GB" in t, t)
ollama(38 * G, 40 * G)
s, t, h = sc.ollama_limits(False)
check("Ollama: other limits in force than in the file", s == "bad" and t == "In force: 38 GB, hard stop at 40 GB. Its settings file says 30 GB and 32 GB." and "setup-host.sh" in h, (t, h))
ollama("max", "max")
check("Ollama: no limits at all in force", sc.ollama_limits(False)[1].startswith("In force: no limit, hard stop at no limit."), sc.ollama_limits(False))
ollama(int(29.5 * G) // 4096 * 4096, 32 * G, "MemoryHigh=30208.5M\nMemoryMax=32G")
check("Ollama: rounding by the kernel is no difference", sc.ollama_limits(False)[0] == "ok", sc.ollama_limits(False))
ollama("max", 32 * G, "MemoryHigh=infinity\nMemoryMax=32G")
check("Ollama: a limit left open on purpose", sc.ollama_limits(False)[0] == "ok", sc.ollama_limits(False))
all_fine(), (sc.LIMITS / "memory.high").unlink()
check("Ollama: not running is not this check's business", sc.ollama_limits(False)[0] == "none")
all_fine(), sc.SETTINGS.unlink()
check("Ollama: no settings file on this server", sc.ollama_limits(False)[0] == "none")
ollama(30 * G, 32 * G, "CPUWeight=20")
check("Ollama: a settings file without memory limits", sc.ollama_limits(False)[0] == "none")
all_fine()

s, t, _ = sc.server_memory(False)
check("server memory: a full swap alone is no problem, and it says why", s == "ok" and "27 GB of 49 GB" in t and "Swap is 97% full. That’s fine" in t, t)
server(swap_free=.9)
check("server memory: a swap with room isn't mentioned", "Swap" not in sc.server_memory(False)[1])
server(left=2.4)
check("server memory: too little left", sc.server_memory(False)[:2] == ("bad", "Only 2.4 GB of 49 GB are free for programs."), sc.server_memory(False))
server(left=4)
check("server memory: 4 GB is enough, but doesn't end a shortage", (sc.server_memory(False)[0], sc.server_memory(True)[0]) == ("ok", "bad"))
server(waiting=14)
check("server memory: programs have to wait for it", sc.server_memory(False)[0] == "bad" and "14% of the last 5 minutes" in sc.server_memory(False)[1], sc.server_memory(False))
server(waiting=3.8)
check("server memory: the worst of a normal week is no problem", sc.server_memory(False)[0] == "ok")
limit_hits(500, 0), server(), sc.server_memory(False)
server(left=40, waiting=11.3), limit_hits(900, 10.6)
s, t, _ = sc.server_memory(False)
check("server memory: Ollama at its own limit is no shortage of the server (New Year's Eve 2026)", s == "ok" and "40 GB of 49 GB" in t and "Ollama waited at its own limit for 11% of the last 5 minutes." in t, (s, t))
check("... nor while the average goes down again", sc.server_memory(False)[0] == "ok")
server(waiting=26), limit_hits(950, 10.6)
check("... but what the others wait for still counts", sc.server_memory(False)[0] == "bad" and "wait for RAM for 15% of" in sc.server_memory(False)[1], sc.server_memory(False))
clock.t += 400
server(waiting=11.3)
check("server memory: Ollama waits without being at its limit, so others push it out: a shortage", sc.server_memory(False)[0] == "bad", sc.server_memory(False))
for f in ("memory.events", "memory.pressure"):
    (sc.LIMITS / f).unlink()
check("... and without those numbers all of it counts", sc.server_memory(False)[0] == "bad", sc.server_memory(False))
server(), (sc.PROC / "pressure/memory").unlink()
check("server memory: works without the waiting times", sc.server_memory(False)[0] == "ok")
all_fine()

check("disk: enough left", sc.disk(False) == ("ok", "193 GB of 501 GB are free.", ""), sc.disk(False))
disk(15)
check("disk: nearly full", sc.disk(False)[0] == "bad" and sc.disk(False)[1].startswith("Only 15 GB of 501 GB are free."), sc.disk(False))
disk(22)
check("disk: 22 GB is enough, but doesn't end a shortage", (sc.disk(False)[0], sc.disk(True)[0]) == ("ok", "bad"))
all_fine()

# ---------------------------------------------------------------- when it counts
r = looks(60)
check("all fine: four checks, no problem", [c["state"] for c in r.values()] == ["ok"] * 4 and not sc.troubles(), r)
own(900), looks(20)
check("a problem has to last before it counts", not sc.troubles())
own(83), looks(20), own(900), looks(20)
check("a short peak starts the wait again", not sc.troubles())
r = looks(40)
now = sc.troubles()
check("after 40 seconds it counts, with a title", len(now) == 1 and now[0]["kind"] == "own" and now[0]["title"] == "RE Bench’s RAM is nearly full" and r["own"]["state"] == "bad", now)
own(940), looks(20)
check("the numbers stay up to date, it's still the same problem", [(x["id"], "940 of" in x["text"]) for x in sc.troubles()] == [(now[0]["id"], True)], sc.troubles())
ollama(38 * G, 40 * G), looks(60)
check("a second one beside it", [x["kind"] for x in sc.troubles()] == ["own", "ollama"], sc.troubles())
own(83), looks(20)
check("right again for a moment doesn't end it", len(sc.troubles()) == 2)
looks(40)
check("right again for 40 seconds does", [x["kind"] for x in sc.troubles()] == ["ollama"])
ended = db.one("SELECT * FROM troubles WHERE kind='own'")
check("and when it ended is kept", ended["ended"] and ended["ended"] > ended["began"], ended)
broken = sc.CHECKS[3]
sc.CHECKS[3] = (broken[0], broken[1], lambda trouble: 1 / 0, broken[3])
r = looks(60)
check("a check that crashes is 'can't be told', the others go on", r["disk"]["state"] == "none" and r["ollama"]["state"] == "bad" and r["own"]["state"] == "ok", r)
sc.CHECKS[3] = broken



def rss():
    return sc._fields(Path("/proc/self/status"))["VmRSS"] // 1024


looks(200 * sc.EVERY)
before = rss()
looks(3000 * sc.EVERY)
check("looking 3,000 times (17 hours) doesn't fill the memory", rss() - before < 20, f"{before} MB, then {rss()} MB")

# ---------------------------------------------------------------- the message
sent = []


async def send(text):
    sent.append(text)

notify.send, notify.SECRET = send, FAKE / "secret/discord_webhook"
put(notify.SECRET, "/api/webhooks/1/x")
db.ex("DELETE FROM troubles")
notify._set("since", str(clock.t)), notify._set("link", "http://192.168.1.10:8095")


def tell():
    """One round of the watcher."""
    sent.clear()
    for kind, ref, text, _ in notify._due():
        asyncio.run(notify.send(text))
        db.ex("INSERT OR REPLACE INTO notify_log VALUES(?,?,?,?)", kind, ref, "sent", clock.t)
    return list(sent)


all_fine(), looks(60)
check("nothing wrong, nothing sent", tell() == [])
ollama(38 * G, 40 * G), looks(20)
check("nothing yet while it doesn't count", tell() == [])
looks(40)
m = tell()
check("one message with what is wrong, what helps and where to look", len(m) == 1 and m[0].startswith("⚠️ **Ollama’s RAM limits aren’t the ones you set.** In force: 38 GB") and "What helps: On the server, run `~/rebench/host/setup-host.sh`" in m[0]
      and m[0].endswith("\n<http://192.168.1.10:8095/#/setup>"), m)
looks(200)
check("not a second time for the same problem", tell() == [])
ollama(30 * G, 32 * G), looks(60)
check("nothing when it is over", tell() == [] and not sc.troubles())
ollama(38 * G, 40 * G), looks(60)
check("again when it comes back", len(tell()) == 1)
notify.save(server=False)
disk(10), looks(60)
check("switched off: no message, but it's still shown", tell() == [] and len(sc.troubles()) == 2 and notify.state()["server"] is False)
notify.save(server=True)
check("switched on again: what was skipped isn't sent afterwards", tell() == [] and notify.state()["server"] is True)
own(900), looks(60), own(83), looks(60)
check("over before it was sent: nothing", tell() == [], sent)

# ---------------------------------------------------------------- what the pages get
import httpx  # noqa: E402

import main  # noqa: E402


async def ask():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://x") as c:
        return [(await c.get(p)).json() for p in ("/api/server", "/api/host", "/api/alerts")] + [(await c.put("/api/alerts", json={"server": False})).json()]

a, h, al, off = asyncio.run(ask())
check("the Setup page gets all four", [c["kind"] for c in a["checks"]] == ["own", "ollama", "memory", "disk"] and a["at"], a)
check("every page gets the open problems", [t["kind"] for t in h["troubles"]] == ["ollama", "disk"] and all(t["title"] and t["help"] for t in h["troubles"]), h["troubles"])
check("the switch is there", al["server"] is True and off["server"] is False, (al, off))

# ---------------------------------------------------------------- the real thing, wherever this runs
import shutil  # noqa: E402
for k, v in REAL.items():
    setattr(sc, k, v)
sc.shutil = shutil
db.ex("DELETE FROM troubles")
real = sc.look()["checks"]
check("real readings: all but Ollama's limits can be read in any container", all(c["state"] != "none" for c in real if c["kind"] in ("memory", "disk")) and "MB" in real[0]["text"] + "MB" * (real[0]["state"] == "none"), real)
print("    ", *(f"{c['name']}: {c['text']}" for c in real), sep="\n     ")

# ---------------------------------------------------------------- does a model fit?
# The check before a model is loaded (agent.ensure_loaded), with a pretend Ollama. The numbers are the server's on 2026-12-28, when it said no with
# 39 GB free: it had counted a table of 14 GB that stays on the disk.
QWEN4, QWEN35, OTHER = "qwen4:35b", "qwen3.5:35b", "other:70b"
SIZES = {QWEN4: 36_980_000_000, QWEN35: 22_070_000_000, OTHER: 42_000_000_000}
TABLES = {QWEN4: [{"name": "blk.0.ffn_down_exps.weight", "type": "Q6_K", "shape": [512, 2048, 256]}, {"name": "per_layer_token_embd.weight", "type": "Q5_0", "shape": [128, 160003584]}],
          QWEN35: [{"name": "token_embd.weight", "type": "Q4_K", "shape": [2048, 248320]}]}
K = 1024
asked, resident = [], []


def server(req):
    path, body = req.url.path, json.loads(req.content or b"{}")
    asked.append((path, body))
    if path == "/api/show":
        return httpx.Response(500) if body["model"] == OTHER else httpx.Response(200, json={"tensors": TABLES[body["model"]]})
    return httpx.Response(200, json={"/api/ps": {"models": resident}, "/api/tags": {"models": [{"name": k, "size": v} for k, v in SIZES.items()]}}.get(path, {}))


def load(model, num_ctx, free):
    """-> "" when it went on and had Ollama load the model, else why not"""
    asked.clear()
    agent.meminfo = lambda: {"MemAvailable": free * 1e9}

    async def go():
        agent.client = httpx.AsyncClient(base_url="http://m", transport=httpx.MockTransport(server))
        await agent.ensure_loaded(1, model, num_ctx)
    try:
        asyncio.run(go())
    except agent.RunError as e:
        return str(e)
    return "" if asked[-1][0] == "/api/generate" and asked[-1][1]["options"]["num_ctx"] == num_ctx else "it never asked Ollama to load it"


calls = lambda: [p for p, _ in asked]
vm.give_memory_back, vm.memory_held = lambda: 0, lambda: " Your virtual machine box is on and holds 8 GB."
why = load(QWEN4, 256 * K, 38.9)
check("Qwen 4 with 256K and 39 GB free is loaded", why == "", why)
check("... its table on the disk is left out", agent.ON_DISK[QWEN4] == 14_080_315_392, agent.ON_DISK)
check("... Ollama is asked for that only once", load(QWEN4, 128 * K, 38.9) == "" and "/api/show" not in calls(), asked)
why = load(QWEN4, 256 * K, 26)
check("too little for 256K: it says how much, and that 128K fits", "needs ~27.4 GB" in why and "only 26.0 GB available" in why and "It fits with 128K to keep in mind instead of 256K." in why and why.endswith("holds 8 GB."), why)
check("... Ollama doesn't get to load it", "/api/generate" not in calls(), asked)
check("... and 128K really fits", load(QWEN4, 128 * K, 26) == "")
why = load(QWEN4, 256 * K, 20)
check("less still: 64K", "It fits with 64K to keep in mind instead of 256K." in why, why)
why = load(QWEN4, 256 * K, 12)
check("far too little: a smaller model", "Try a smaller model. Your virtual machine" in why and "It fits" not in why, why)
why = load(QWEN4, 128 * K, 22.0)
check("6 GB always stay for the other services", "needs ~22.1 GB" in why and load(QWEN4, 128 * K, 22.2) == "", why)
why = load(QWEN35, 256 * K, 26)
check("a model without such a table counts as before", "needs ~26.6 GB" in why and load(QWEN35, 256 * K, 27) == "" and agent.ON_DISK[QWEN35] == 0, why)
why = load(OTHER, 128 * K, 39)
check("Ollama doesn't say: all of it counts, and the next time it is asked again", "needs ~41.2 GB" in why and OTHER not in agent.ON_DISK, why)
TABLES[QWEN35] = [{"name": "per_layer_token_embd.weight", "type": "Q9_NEW", "shape": [128, 160003584]}]
agent.ON_DISK.clear()
why = load(QWEN35, 256 * K, 26)
check("a table packed in a way it doesn't know counts, too", "needs ~26.6 GB" in why, why)
resident.append({"name": QWEN4, "size": 19_400_000_000, "size_vram": 5_400_000_000})
check("a model that is in memory already: no check", load(QWEN4, 256 * K, 5) == "" and calls() == ["/api/ps", "/api/generate"], asked)

print("ALL PASSED" if not failed else f"{failed} FAILED")
sys.exit(bool(failed))
