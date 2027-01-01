"""Other engines next to Ollama, or in its place: llama.cpp's server, Strata, Basalt, or another program with OpenAI's chat interface.

Each is one address in ENGINE_URL (several with commas between). Whoever runs it decides which model it holds and how much that can keep in mind.
RE Bench lists the model with an @ in front of its name, so a project picks it like any other. How to start each of them, and what was
measured: docs/engines.md.

Only the words on the wire are here. Rounds, tools, memory and everything else stay in agent.py and are the same for every engine."""
import asyncio
import json
import os
import random
import re
import time

import httpx

KEY = os.environ.get("ENGINE_KEY", "").strip()
NAMES = {"strata": "Strata", "basalt": "Basalt", "llamacpp": "llama.cpp", "vllm": "vLLM", "sglang": "SGLang"}
HOLD = 3            # seconds an answer to "what are you, and what do you hold" counts: every open page asks for it
BUSY = 120          # seconds it may keep us waiting for that answer: while a big model is loaded, the whole server stands still now and then
LOAD_S = 1800       # this long it may take to load its model


class Trouble(Exception):
    """It can't go on like this, with a reason people understand."""


class Glitch(Exception):
    """What came back can't be used; the model may try again."""


class Gone(Exception):
    """It stopped, or is starting again; the same once more when it is back."""


def ours(model: str | None) -> bool:
    return bool(model) and model.startswith("@")


def _json(r) -> dict:
    try:
        d = r.json()
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def reason(text: str) -> str:
    """The sentence in an error: {"error": {"message": ...}}, {"error": "..."} or plain text"""
    try:
        d = json.loads(text)
        e = d.get("error", d) if isinstance(d, dict) else d
        text = str(e.get("message") or e) if isinstance(e, dict) else str(e)
    except ValueError:
        pass
    return text.strip()[:500]


# ---------------------------------------------------------------- what they are and what they hold

class Engine:
    """One address, and what was heard from there last"""
    def __init__(self, url: str):
        self.url = re.sub(r"/+(v1/*)?$", "", url.strip())
        self.client = httpx.AsyncClient(base_url=self.url, headers={"Authorization": f"Bearer {KEY}"} if KEY else {}, timeout=httpx.Timeout(30, connect=3))
        self.at, self.it, self.heard = 0.0, None, 0.0

    async def look(self, fresh: bool = False) -> dict | None:
        """What it is and what it holds right now. None: it doesn't answer."""
        if fresh or time.time() - self.at > HOLD:
            self.it = await self._look()
            self.at = time.time()
        return self.it

    async def _look(self) -> dict | None:
        try:
            health, listed = await self.client.get("/health", timeout=4), await self.client.get("/v1/models", timeout=4)
        except httpx.TimeoutException:      # late, not gone: what it said last still counts
            return self.it if time.time() - self.heard < BUSY else None
        except httpx.HTTPError:
            return None
        self.heard = time.time()
        h, rows = _json(health), [x for x in _json(listed).get("data") or [] if isinstance(x, dict) and x.get("id") and not x.get("alias_of")]
        kind = str(h.get("service") or (rows[0].get("owned_by") if rows else "") or "").lower()
        shut = {401: "wants a key (ENGINE_KEY)", 403: "refuses RE Bench"}.get(listed.status_code)
        it = {"name": NAMES.get(kind, "the other engine"), "shut": f"{shut}: {reason(listed.text)}" if shut else None, "models": [],
              "starting": health.status_code == 503 or listed.status_code == 503 or h.get("loading") is True}
        for x in rows:
            meta, state = x.get("meta") or {}, (x.get("status") or {}).get("value")
            ctx = next((int(v) for v in (x.get("context_length"), x.get("max_model_len"), meta.get("n_ctx")) if v), None)
            kinds = (x.get("architecture") or {}).get("input_modalities")
            if ctx is None or kinds is None:            # an older llama.cpp says it here
                p = {}
                try:
                    p = _json(await self.client.get("/props", timeout=4))
                except httpx.HTTPError:
                    pass
                ctx = ctx or int((p.get("default_generation_settings") or {}).get("n_ctx") or 0) or None
                kinds = kinds or [k for k, on in (p.get("modalities") or {}).items() if on]
            it["models"].append({"id": x["id"], "ctx": ctx, "vision": "image" in kinds or "vision" in kinds, "size": meta.get("size") or None, "quant": meta.get("ftype"),
                                 "loaded": health.status_code < 500 and h.get("loaded") is not False and h.get("asleep") is not True and state in (None, "loaded")})     # not all have /health
        return it

    async def free(self) -> bool:
        """Asks it to give its memory back, because another engine needs it now. False: it still holds its model."""
        for m in ((await self.look(fresh=True)) or {}).get("models", []):
            if not m["loaded"]:
                continue
            for path, body in (("/unload", {}), ("/models/unload", {"model": m["id"]})):        # Strata and Basalt, llama.cpp with several models
                try:
                    r = await self.client.post(path, json=body, timeout=120)
                except httpx.HTTPError:
                    return False
                if r.status_code == 200:
                    break
            else:
                return False            # a llama.cpp with one model keeps it for as long as it runs
        self.at = 0.0
        return True


ALL = [Engine(u) for u in re.split(r"[,\s]+", os.environ.get("ENGINE_URL", "")) if u]


async def look(fresh: bool = False) -> list[dict]:
    """What those that answer are, and what they hold right now"""
    return [it for it in await asyncio.gather(*[e.look(fresh) for e in ALL]) if it]


async def models() -> list[dict]:
    """Their models for the menus"""
    return [{"name": "@" + m["id"], "size": m["size"], "params": None, "quant": m["quant"], "family": None, "loaded": m["loaded"], "engine": it["name"], "ctx": m["ctx"]}
            for it in await look() for m in it["models"]]


async def about(model: str) -> dict:
    """One of their models, or {}"""
    return next((m for it in await look() for m in it["models"] if "@" + m["id"] == model), {})


def _holder(model: str) -> Engine:
    """Where a model was seen last"""
    return next((e for e in ALL if e.it and any("@" + m["id"] == model for m in e.it["models"])), ALL[0])


def numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]


# GB of RAM their models take, if they run on this server: one number, or one for each address in the same order. Empty: it isn't checked
GB = numbers(os.environ.get("ENGINE_GB", ""))


def ram(model: str) -> float:
    """GB its model takes, 0 if nobody said"""
    at = ALL.index(_holder(model)) if ALL else 0
    return (GB[at] if at < len(GB) else GB[-1]) if GB else 0.0


def client(model: str) -> httpx.AsyncClient:
    return _holder(model).client


async def rows() -> list[dict]:
    """A line about each for the Setup page. Never a problem there: somebody may have stopped it on purpose."""
    out = []
    for e in ALL:
        it, state = await e.look(fresh=True), "none"
        if not it:
            text = f"It doesn’t answer at {e.url}. Projects with its model can’t work until it runs again."
        elif it["shut"]:
            text = f"{it['name']} {it['shut']}"
        elif not it["models"]:
            text = f"{it['name']} is starting." if it["starting"] else f"{it['name']} has no model."
        else:
            state, m = "ok", it["models"][0]
            text = (f"{it['name']} has {m['id']}" + (f" and {len(it['models']) - 1} more" if len(it["models"]) > 1 else "") + (f", which keeps up to {m['ctx'] // 1024}K in mind" if m["ctx"] else "")
                    + (". It’s loaded." if m["loaded"] else ". It loads when a job needs it."))
        out.append({"kind": "engine", "name": "The engine next to Ollama" if os.environ.get("OLLAMA_URL", "x").strip() else "The engine", "state": state, "text": text[0].upper() + text[1:], "help": ""})
    return out


# ---------------------------------------------------------------- loading and making room

def _find(model: str) -> tuple[Engine | None, dict]:
    """Who has this model, from what was heard last. Nobody, and nobody who is still starting: says why."""
    for e in ALL:
        for m in (e.it or {}).get("models", []):
            if "@" + m["id"] == model:
                return e, m
    if any(e.it and e.it["starting"] for e in ALL):
        return None, {}
    why = []
    for e in ALL:
        if e.it is None:
            why.append(f"the other engine doesn't answer at {e.url}. Start it there, then ask again")
        elif e.it["shut"]:
            why.append(f"{e.it['name']} {e.it['shut']}")
        else:
            why.append(f"{e.it['name']} now has {' and '.join(m['id'] for m in e.it['models']) or 'no model'}, not {model[1:]}. Pick one that is there in the project's settings")
    raise Trouble("; ".join(why) or "no other engine is set up here (ENGINE_URL)")


async def make_room(model: str):
    """Before this model is loaded, the other engines give their memory back: two big models at the same time fit on hardly any server."""
    await look()
    for e in ALL:
        if e is not _holder(model):
            await e.free()


async def load(model: str, tick=lambda: None) -> dict:
    """Waits until an engine holds this model and says what is known about it. tick is called again and again: it may raise to stop the waiting."""
    end, asked, lost = time.time() + LOAD_S, None, None
    try:
        while True:
            tick()
            await look(fresh=True)
            try:
                e, m = _find(model)
                lost = None
            except Trouble:
                lost = lost or time.time()
                if all(x.it for x in ALL) or time.time() - lost > (BUSY if asked else 20):       # all of them have answered, or one has been silent for too long
                    raise
                await asyncio.sleep(1)
                continue
            if e and m["loaded"] and not e.it["starting"]:
                return {**m, "name": e.it["name"]}
            if asked and asked.done():
                r = asked.result()                  # raises when the connection broke
                if r.status_code == 200 and e:      # it has answered, so it's there, whatever else it says about itself
                    return {**m, "loaded": True, "name": e.it["name"]}
                if r.status_code not in (200, 429, 503):
                    raise Trouble(f"{e.it['name'] if e else 'the other engine'} could not load {model[1:]}: {reason(r.text)}")
                asked = None
            if e and not e.it["starting"] and not asked:        # it loads with the first question: one word is enough
                asked = asyncio.create_task(e.client.post("/v1/chat/completions", json={"model": m["id"], "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 1, **QUIET},
                                                          timeout=httpx.Timeout(LOAD_S, connect=10)))
            if time.time() > end:
                raise Trouble(f"{model[1:]} was still loading after {LOAD_S // 60} minutes")
            await asyncio.sleep(1)
    except httpx.HTTPError as x:
        raise Trouble(f"the other engine stopped while it was loading ({type(x).__name__}). Look at what it says there")
    finally:
        if asked and not asked.done():
            asked.cancel()


async def free() -> list[str]:
    """Asks all of them to give their memory back, because Ollama needs it now. -> the names of those that still hold their model"""
    return [e.it["name"] if e.it else "the other engine" for e in ALL if not await e.free()]


async def back(model: str, tick=lambda: None, seconds: int = 300) -> bool:
    """Waits for its engine to answer again after it stopped in the middle of something, or was busy."""
    end, e = time.time() + seconds, _holder(model)
    await asyncio.sleep(3)
    while time.time() < end:
        tick()
        it = await e.look(fresh=True)
        if it and not it["starting"] and it["models"]:
            return True
        await asyncio.sleep(1)
    return False


# ---------------------------------------------------------------- talking

QUIET = {"chat_template_kwargs": {"enable_thinking": False}}        # without thoughts


def written(messages: list[dict]) -> list[dict]:
    """Our conversation the way this interface wants it. What the model wrote goes back exactly as it came: with a single letter changed the engine
    has to read everything after it again."""
    out, ids, n = [], [], 0
    for m in messages:
        x = {"role": m["role"], "content": m["content"]}
        if m["role"] == "assistant":
            ids = []
            if m.get("thinking"):
                x["reasoning_content"] = m["thinking"]
            for c in m.get("tool_calls") or []:
                n += 1
                f = c["function"]
                ids.append(c.get("id") or f"call_{n}")
                args = c.get("written")
                x.setdefault("tool_calls", []).append({"id": ids[-1], "type": "function", "function": {
                    "name": f["name"], "arguments": args if args is not None else json.dumps(f.get("arguments") or {}, ensure_ascii=False)}})
        elif m["role"] == "tool":
            x.update(name=m.get("tool_name"), tool_call_id=ids.pop(0) if ids else f"call_{n}")
        elif m.get("images"):       # pictures first, as Ollama does it
            x["content"] = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + p}} for p in m["images"]] + [{"type": "text", "text": m["content"]}]
        out.append(x)
    return out


CALL = re.compile(r"<tool_call>\s*<function=([^>\n]+)>(.*?)</function>\s*(?:</tool_call>|$)", re.S)
ARG = re.compile(r"<parameter=([^>\n]+)>\n?(.*?)\n?</parameter>", re.S)


def calls_in(text: str) -> tuple[str, list[dict]]:
    """Calls of tools the engine left in the answer because they weren't offered. RE Bench has more tools than it offers at once and adds one when
    the model asks for it, so it has to see these too. -> (the words before them, the calls)"""
    found = [{"function": {"name": n.strip(), "arguments": {k.strip(): v for k, v in ARG.findall(body)}}} for n, body in CALL.findall(text)]
    return (text[:text.index("<tool_call>")].strip(), found) if found else (text, [])


# The engine itself is the trouble, not what the model wrote. Their servers stay up then, start it again with the next question, and say it in the answer
DEAD = re.compile(r"(?i)\bengine\b.{0,40}\b(stopped|ended|exited|died|crashed|restarted|unavailable|not running|did not (start|answer))|next request restarts it")


def _call(c: dict) -> dict:
    """One finished call. Arguments that are no JSON stay text: agent.py tells the model so."""
    try:
        args = json.loads(c["args"] or "{}")
    except ValueError:
        args = c["args"]
    return {"id": c["id"], "written": c["args"] or "{}", "function": {"name": c["name"], "arguments": args}}


async def _refused(r, model: str):
    why = reason((await r.aread()).decode("utf-8", "replace"))
    if r.status_code in (401, 403):
        raise Trouble(f"the other engine refused the request: {why}")
    if r.status_code == 400 and re.search(r"(?i)context|too long|exceed|max.{0,12}token", why):
        raise Trouble(f"the conversation no longer fits into what {model[1:]} can keep in mind there ({why})")
    if r.status_code in (429, 503) or DEAD.search(why):
        raise Gone(why or "busy")
    if r.status_code >= 500:
        raise Glitch(why or f"error {r.status_code}")
    raise Trouble(f"the other engine answered with error {r.status_code}: {why}")


async def talk(model: str, messages: list[dict], tools: list | None = None):
    """One answer of the model, piece by piece as Ollama gives it: {"thinking"}, {"content"}, {"tool_calls"}, in the end {"done"} with the numbers.
    An empty piece only says that it is still there."""
    body = {"model": model[1:], "messages": written(messages), "stream": True, "stream_options": {"include_usage": True},
            "seed": random.randrange(1, 1 << 31)}       # new every time, as with Ollama. Strata would draw the same numbers again, and with them the same slip
    if tools:
        body["tools"] = tools
    calls, use, tim, end, text = {}, {}, {}, None, ""
    t0, first = time.time(), None
    try:
        async with _holder(model).client.stream("POST", "/v1/chat/completions", json=body, timeout=httpx.Timeout(None, connect=10)) as r:
            if r.status_code != 200:
                await _refused(r, model)
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    yield {}
                    continue
                if line[5:].strip() == "[DONE]":
                    end = end or "stop"
                    break
                try:
                    d = json.loads(line[5:])
                except ValueError:
                    raise Glitch(f"it sent something unreadable: {line[:120]}")
                if d.get("error"):
                    why = reason(line[5:])
                    raise (Gone if DEAD.search(why) else Glitch)(why)
                use, tim = d.get("usage") or use, d.get("timings") or tim
                for c in d.get("choices") or []:
                    x = c.get("delta") or {}
                    thought = x.get("reasoning_content") or x.get("reasoning")
                    if thought or x.get("content") or x.get("tool_calls"):
                        first = first or time.time()
                    if thought:
                        yield {"thinking": thought}
                    if x.get("content"):
                        text += x["content"]
                        yield {"content": x["content"]}
                    for t in x.get("tool_calls") or []:
                        k, f = calls.setdefault(t.get("index", len(calls)), {"id": None, "name": "", "args": ""}), t.get("function") or {}
                        k["id"], k["name"], k["args"] = t.get("id") or k["id"], k["name"] + (f.get("name") or ""), k["args"] + (f.get("arguments") or "")
                        yield {}
                    end = c.get("finish_reason") or end
    except httpx.TransportError as e:
        raise Gone(f"{type(e).__name__}: {e}".strip(": "))
    if end is None:
        raise Glitch("the model's output stream ended early")
    done = [_call(c) for _, c in sorted(calls.items())]
    if end == "length":
        if not done and not text.strip():
            raise Glitch("it ran out of room in the middle of its thoughts")
        done = [c for c in done if isinstance(c["function"]["arguments"], dict)]      # the last one may be cut off
    left = None
    if tools and not done:
        left, done = calls_in(text)
    now = time.time()
    n, wrote = use.get("completion_tokens"), now - (first or now)
    yield {"tool_calls": done, "left": left, "done": {
        "prompt": use.get("prompt_tokens"), "out": n,
        "read_tps": tim.get("prompt_per_second") or None, "write_tps": tim.get("predicted_per_second") or (n / wrote if n and wrote > .5 else None), "seconds": now - t0}}


async def note(model: str, messages: list[dict]) -> str:
    """One short answer as a JSON object, without thinking (agent.reflect)"""
    body = {"model": model[1:], "messages": written(messages), "stream": False, "response_format": {"type": "json_object"}, **QUIET}
    r = await _holder(model).client.post("/v1/chat/completions", json=body, timeout=httpx.Timeout(600, connect=10))
    if r.status_code != 200:
        raise Trouble(f"{r.status_code}: {reason(r.text)}")
    return ((_json(r).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
