"""Checks for what makes a model faster (app/agent.py): guessing ahead, reading in larger portions, and the way back when the graphics card is full.
With a pretend Ollama, so it needs no model and no network:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777 --tmpfs /tmp:mode=1777 -v <repo>/app:/app:ro \\
  -v <repo>/bench:/b:ro rebench:latest python3 /b/test_pace.py"""
import asyncio
import json
import sys
import time

sys.path.insert(0, "/app")
import httpx  # noqa: E402

import agent  # noqa: E402
import db  # noqa: E402  (needs an empty /data)

bad = 0
K = 1024


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:600]}"), flush=True)


SHOWS = {"big": {"capabilities": ["vision"], "model_info": {"qwen4exp.nextn_predict_layers": 1}}, "old": {"capabilities": ["tools"], "model_info": {"qwen35moe.block_count": 40}},
         "small": {"capabilities": ["tools"], "model_info": {}}}
SIZES = {"big": 36e9, "old": 22e9, "small": 5e9}
asked, full, breaks = [], lambda o: False, None       # what came in, when the card is full, and what goes wrong in the middle of an answer


def ollama(r):
    body = json.loads(r.content or b"{}")
    o = body.get("options") or {}
    asked.append((r.url.path, body.get("model"), o))
    if r.url.path == "/api/show":
        return httpx.Response(200, json=SHOWS[body["model"]]) if body["model"] in SHOWS else httpx.Response(404, json={"error": "not found"})
    if r.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": k, "size": v} for k, v in SIZES.items()]})
    if r.url.path == "/api/ps":
        return httpx.Response(200, json={"models": [{"name": k} for k in SIZES]})     # loaded already, so memory isn't looked at
    if r.url.path == "/api/generate":
        return httpx.Response(500, json={"error": "model failed to load, this may be due to resource limitations or an internal error"}) if full(o) else httpx.Response(200, json={"done": True})
    wrong = breaks and breaks(o)
    if wrong:
        kind, why = wrong
        return httpx.Response(500, json={"error": why}) if kind == "at once" else httpx.Response(200, text=json.dumps({"message": {"thinking": "Let me"}}) + "\n" + json.dumps({"error": why}) + "\n")
    return httpx.Response(200, text=json.dumps({"message": {"content": "It is a pump."}}) + "\n" + json.dumps({"done": True, "message": {}, "prompt_eval_count": 9, "eval_count": 5}) + "\n")


def go(what):
    """Runs it with a fresh client: each asyncio.run is a world of its own"""
    async def inner():
        agent.client = httpx.AsyncClient(base_url="http://m", transport=httpx.MockTransport(ollama))
        return await what()
    return asyncio.run(inner())


def options(model, ctx):
    async def one():
        agent.PACE[1] = await agent.pace(model, ctx)
        return agent.options(1, ctx)
    o = go(one)
    agent.PACE.pop(1)
    return o


# ---------------------------------------------------------------- what is asked for
base = lambda ctx, **more: {"num_ctx": ctx, "num_thread": 8, **more}
check("a model that guesses ahead is told how far, and reads in larger portions", options("big", 64 * K) == base(64 * K, draft_num_predict=1, num_batch=1024), options("big", 64 * K))
check("... asked about only once", [a[:2] for a in asked].count(("/api/show", "big")) == 1 and options("big", 64 * K) and [a[:2] for a in asked].count(("/api/show", "big")) == 1, asked)
check("one that doesn't guess ahead: only the portions", options("old", 64 * K) == base(64 * K, num_batch=1024), options("old", 64 * K))
check("one that fits on the cards stays as it is", options("small", 64 * K) == base(64 * K), options("small", 64 * K))
check("one Ollama knows nothing about too, and it is asked about again", options("gone", 64 * K) == base(64 * K) and "gone" not in agent.ABOUT, options("gone", 64 * K))
check("whether it can look at pictures is known by the way", [go(lambda m=m: agent.has_vision(m)) for m in ("big", "old", "gone")] == [True, False, False])
check("up to 128K, not at 256K: there the model wouldn't load", ["num_batch" in options("big", n * K) for n in (16, 32, 64, 128, 256)] == [True] * 4 + [False])
was = agent.BATCH_TOKENS
agent.BATCH_TOKENS = ""
check("it can be switched off", options("big", 64 * K) == base(64 * K, draft_num_predict=1))
agent.BATCH_TOKENS = was


# ---------------------------------------------------------------- the graphics card is full
def job(model="big", ctx=64 * K):
    """One whole job against the pretend Ollama -> (how it ended, its notes, the portions asked for in every request that runs the model)"""
    pid = db.ex("INSERT INTO projects(name,created,model,num_ctx) VALUES('x',?,?,?)", time.time(), model, ctx)
    db.project_dir(pid).mkdir(parents=True, exist_ok=True)
    rid = db.ex("INSERT INTO runs(project_id,prompt,model,num_ctx,status,created) VALUES(?,'What is it?',?,?,'queued',?)", pid, model, ctx, time.time())
    asked.clear()
    go(lambda: agent.run_agent(rid))
    r = db.one("SELECT status, error, answer FROM runs WHERE id=?", rid)
    return r, [s["content"] for s in db.q("SELECT content FROM steps WHERE run_id=? AND kind='status' ORDER BY id", rid)], [o.get("num_batch") for p, _, o in asked if p in ("/api/generate", "/api/chat")]


agent.reflect = lambda *a: asyncio.sleep(0)
fell_back = lambda notes: sum("It goes on in small ones" in x for x in notes)
r, notes, portions = job()
check("room enough: every request the same, or Ollama would load the model again", r["status"] == "done" and r["answer"] == "It is a pump." and set(portions) == {1024} and len(portions) >= 2 and not fell_back(notes), (r, notes, portions))

full = lambda o: "num_batch" in o
r, notes, portions = job()
check("no room when it loads: loaded again with small portions, and the job goes on", r["status"] == "done" and portions[:2] == [1024, None] and set(portions[1:]) == {None} and fell_back(notes) == 1, (r, notes, portions))
r, notes, portions = job()
check("... the next job doesn't try it again", r["status"] == "done" and set(portions) == {None} and not fell_back(notes), (r, notes, portions))
r, notes, portions = job(ctx=32 * K)
check("... another context does", r["status"] == "done" and portions[:2] == [1024, None], (r, portions))
agent.TOO_FULL.update({k: time.time() - 13 * 3600 for k in agent.TOO_FULL})
full = lambda o: False
r, notes, portions = job()
check("... and after half a day it tries again", set(portions) == {1024}, portions)

full = lambda o: True
r, notes, portions = job()
check("it can't be loaded at all: the job says so, after one more try", r["status"] == "failed" and "could not load big" in r["error"] and portions == [1024, None], (r, portions))
full = lambda o: False
agent.TOO_FULL.clear()

for how, why in (("at once", "model runner has unexpectedly stopped, this may be due to resource limitations or an internal error"), ("later", "an error was encountered while running the model: unexpected EOF"),
                 ("later", "an error was encountered while running the model: CUDA error: out of memory")):
    breaks = lambda o: (how, why) if "num_batch" in o else None
    r, notes, portions = job()
    check(f"the card gets full in the middle of a job ({how}: {why[-24:]}): the same step again in small portions", r["status"] == "done" and portions == [1024, 1024, None] and fell_back(notes) == 1
          and not any("malformed" in x for x in notes), (r, notes, portions))
    agent.TOO_FULL.clear()

tries = []
breaks = lambda o: ("later", "failed to parse tool call: XML syntax error on line 3: unexpected EOF, memory") if not tries.append(1) and len(tries) == 1 else None
r, notes, portions = job()
check("a tool call it can't read is something else: nothing changes", r["status"] == "done" and set(portions) == {1024} and not fell_back(notes) and any("malformed" in x for x in notes), (r, notes, portions))
breaks = lambda o: ("at once", "model runner has unexpectedly stopped")
r, notes, portions = job()
check("it keeps breaking: the job ends instead of trying for ever", r["status"] == "failed" and "unexpectedly stopped" in r["error"] and portions == [1024, 1024, None], (r, notes, portions))
breaks = None

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
