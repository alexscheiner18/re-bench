"""Checks for a second engine next to Ollama (app/engine.py): llama.cpp, Strata, Basalt and others with OpenAI's chat interface.
With pretend ones that answer the way the real ones do, so it needs no model and no network:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777 --tmpfs /tmp:mode=1777 -v <repo>/app:/app:ro \\
  -v <repo>/bench:/b:ro rebench:latest python3 /b/test_engine.py"""
import asyncio
import base64
import json
import os
import struct
import sys
import time

os.environ["ENGINE_URL"] = "http://e:8080/v1/"
os.environ["ENGINE_KEY"] = "k3y"
sys.path.insert(0, "/app")
import httpx  # noqa: E402

import agent  # noqa: E402
import db  # noqa: E402  (needs an empty /data)
import engine  # noqa: E402
import story  # noqa: E402

bad = 0
K = 1024
M = "@qwen4-35b-a3b-q4"


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:900]}"), flush=True)


# ---------------------------------------------------------------- the pretend engines
class Engine:
    """kind: strata, basalt, llama, old (a llama.cpp that says less) or vllm. say: what it streams, one list of events per question."""
    def __init__(self, kind="strata", loaded=True, ctx=131072, say=(), model=M[1:], vision=False):
        self.kind, self.loaded, self.ctx, self.say, self.model, self.vision = kind, loaded, ctx, list(say), model, vision
        self.asked, self.down, self.starting, self.loads, self.silent, self.late = [], False, 0, None, False, 0

    def row(self):
        r = {"id": self.model, "object": "model", "owned_by": {"llama": "llamacpp", "old": "llamacpp"}.get(self.kind, self.kind)}
        kinds = ["text"] + ["image"] * self.vision
        if self.kind in ("strata", "basalt"):
            r.update(max_model_len=self.ctx, context_length=self.ctx, architecture={"input_modalities": kinds}, status={"value": "loaded" if self.loaded else "unloaded"})
        elif self.kind == "llama":
            r.update(architecture={"input_modalities": kinds}, meta={"n_ctx": self.ctx, "n_ctx_train": 1 << 20, "size": 22 * 10 ** 9, "ftype": "Q4_K - Medium"})
        elif self.kind == "vllm":
            r.update(max_model_len=self.ctx)
        return r

    def __call__(self, r):
        body, path = json.loads(r.content or b"{}"), r.url.path
        self.asked.append((path, body, r.headers.get("authorization")))
        if self.down:
            raise httpx.ConnectError("refused")
        if self.late and path in ("/health", "/v1/models"):
            self.late -= 1
            raise httpx.ReadTimeout("late")
        if self.starting:
            self.starting -= path == "/health"
            return httpx.Response(503, json={"error": {"message": "Loading model", "type": "unavailable_error", "code": 503}})
        if path == "/health" and self.kind == "other":
            return httpx.Response(404, json={"detail": "Not Found"})
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", **({"service": self.kind, "loaded": self.loaded} if self.kind in ("strata", "basalt") else {})})
        if path == "/v1/models":
            return httpx.Response(200, json={"object": "list", "data": [self.row()] + ([{**self.row(), "id": "another-name", "alias_of": self.model}] if self.kind == "strata" else [])})
        if path == "/props":
            return httpx.Response(200, json={"default_generation_settings": {"n_ctx": self.ctx}, "modalities": {"vision": self.vision, "audio": False}})
        if path == "/unload" and self.kind in ("strata", "basalt"):
            self.loaded = False
            return httpx.Response(200, json={"status": "unloaded"})
        if path != "/v1/chat/completions":
            return httpx.Response(404, json={"error": {"message": "not found"}})
        if not self.loaded:
            if self.loads:
                return self.loads
            self.loaded = not self.silent
        if not body.get("stream"):
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"lessons": []}'}}]})
        events = self.say.pop(0) if self.say else [words("It is a pump."), END]
        if isinstance(events, httpx.Response) or isinstance(events, Exception):
            if isinstance(events, Exception):
                raise events
            return events
        return httpx.Response(200, stream=Stream(events))


class Stream(httpx.AsyncByteStream):
    def __init__(self, events):
        self.events = events

    async def __aiter__(self):
        for e in self.events:
            if isinstance(e, Exception):
                raise e
            yield (e if isinstance(e, str) else "data: " + json.dumps(e) + "\n\n").encode()


piece = lambda end=None, **d: {"choices": [{"index": 0, "delta": d, "finish_reason": end}]}
words, thoughts = lambda t: piece(content=t), lambda t: piece(reasoning_content=t)
END = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 900, "completion_tokens": 100, "total_tokens": 1000},
       "timings": {"prompt_per_second": 1286.04, "predicted_per_second": 95.46}}
OVER = "data: [DONE]\n\n"
call = lambda i, name="", args="", cid=None: piece(tool_calls=[{"index": i, **({"id": cid} if cid else {}), "type": "function", "function": {**({"name": name} if name else {}), "arguments": args}}])

ollama_loaded, ollama_asked, ollama_down = [], [], False


def ollama(r):
    body = json.loads(r.content or b"{}")
    ollama_asked.append((r.url.path, body))
    if ollama_down:
        raise httpx.ConnectError("refused")
    if r.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "small:1b", "size": 10 ** 9}, {"name": "big:35b", "size": 2 * 10 ** 9}]})
    if r.url.path == "/api/ps":
        return httpx.Response(200, json={"models": [{"name": n, "size": 10 ** 9, "size_vram": 10 ** 9} for n in ollama_loaded]})
    if r.url.path == "/api/generate":
        if body.get("keep_alive") == 0:
            ollama_loaded[:] = []
        elif body["model"] not in ollama_loaded:
            ollama_loaded.append(body["model"])
        return httpx.Response(200, json={"done": True})
    if r.url.path == "/api/show":
        return httpx.Response(200, json={"capabilities": [], "model_info": {}})
    if r.url.path == "/api/version":
        return httpx.Response(200, json={"version": "0"})
    return httpx.Response(200, text=json.dumps({"message": {"content": "It is a valve."}}) + "\n" + json.dumps({"done": True, "message": {}, "prompt_eval_count": 90, "prompt_eval_duration": 10 ** 9, "eval_count": 30, "eval_duration": 10 ** 9}) + "\n")


def go(what, e):
    """Runs it with fresh clients: each asyncio.run is a world of its own"""
    async def inner():
        agent.client = httpx.AsyncClient(base_url="http://m", transport=httpx.MockTransport(ollama))
        here = []
        for i, x in enumerate(e if isinstance(e, list) else [e]):
            here.append(engine.Engine(["http://e:8080/v1/", "http://f:8081"][i]))
            here[-1].client = httpx.AsyncClient(base_url=here[-1].url, headers={"Authorization": f"Bearer {engine.KEY}"}, transport=httpx.MockTransport(x))
        engine.ALL[:] = here
        return await what()
    return asyncio.run(inner())


def raised(what, e, kind):
    try:
        go(what, e)
    except kind as x:
        return str(x)
    except Exception as x:
        return f"{type(x).__name__} instead: {x}"
    return "nothing"


was_sleep = asyncio.sleep
engine.asyncio.sleep = lambda s: was_sleep(0)            # waiting for an engine takes no time here

# ---------------------------------------------------------------- what it is and what it holds
check("the address may end in /v1 or not", [e.url for e in engine.ALL] == ["http://e:8080"], [e.url for e in engine.ALL])
first = lambda: _first(engine.look())


async def _first(x):
    return next(iter(await x), None)


for kind, name, more in (("strata", "Strata", {}), ("basalt", "Basalt", {}), ("llama", "llama.cpp", {"size": 22 * 10 ** 9, "quant": "Q4_K - Medium"}), ("old", "llama.cpp", {}), ("vllm", "vLLM", {})):
    e = Engine(kind, vision=kind in ("strata", "old"))
    it = go(first, e)
    want = {"id": M[1:], "ctx": 131072, "vision": kind in ("strata", "old"), "size": None, "quant": None, "loaded": True, **more}
    check(f"{kind}: recognized, with what it holds", it and it["name"] == name and it["models"] == [want] and not it["shut"] and not it["starting"], it)
e = Engine("other")
it = go(first, e)
check("one nobody has heard of, without a health page: ready all the same", it and it["name"] == "the other engine" and it["models"][0]["loaded"] and it["models"][0]["ctx"] == 131072, it)
e = Engine("llama")
check("the key goes along", all(k == "Bearer k3y" for _, _, k in e.asked), e.asked[:2])
e = Engine(loaded=False)
check("one that has put its model away", go(first, e)["models"][0]["loaded"] is False)
e.down = True
check("one that doesn't answer", go(first, e) is None)
check("one that is still starting", go(first, setattr(x := Engine(), "starting", 2) or x)["starting"] is True)
locked = lambda r: httpx.Response(200, json={"status": "ok", "service": "strata", "loaded": True}) if r.url.path == "/health" else httpx.Response(401, json={"error": {"message": "invalid api key"}})
got = raised(lambda: engine.load(M), locked, engine.Trouble)
check("one that wants another key says so", got == "Strata wants a key (ENGINE_KEY): invalid api key", got)
door = lambda r: httpx.Response(403, json={"error": {"type": "forbidden", "message": "Host 'e:8080' is not allowed"}})       # Strata, asked under a name it doesn't know
row = lambda: _first(engine.rows())
check("one that lets nobody in under this name: its own reason is passed on, also to the Setup page", go(row, door)["text"] == "The other engine refuses RE Bench: Host 'e:8080' is not allowed"
      and "not allowed" in raised(lambda: engine.load(M), door, engine.Trouble), go(row, door))


async def three():
    return [await engine.look() for _ in range(3)]
e = Engine()
go(three, e)
check("asked for by every open page, it isn't bothered each time", len(e.asked) == 2, e.asked)

# ---------------------------------------------------------------- the menus and the bar at the top
names = lambda ms: [m["name"] for m in ms]
e = Engine()
ms = go(agent.list_models, e)
check("the menu has Ollama's models first, then the other engine's", names(ms) == ["big:35b", "small:1b", M] and ms[2]["engine"] == "Strata" and ms[2]["ctx"] == 131072 and ms[2]["loaded"], ms)
ollama_down = True
check("Ollama is down: the other engine's are there all the same", names(go(agent.list_models, e)) == [M])
st = go(agent.host_status, e)
check("... and the bar doesn't say that nothing answers", st["ollama"] is True and [m["name"] for m in st["loaded"]] == [M] and st["loaded"][0]["engine"] == "Strata" and st["loaded"][0]["context"] == 131072, st["loaded"])
e.down = True
check("both are down: the menu says so", raised(agent.list_models, e, httpx.HTTPError) == "refused")
check("... and so does the bar", go(agent.host_status, e)["ollama"] is False)
ollama_down = False
check("the other one is down: everything as without it", names(go(agent.list_models, e)) == ["big:35b", "small:1b"] and go(agent.host_status, e)["ollama"] is True)
was = agent.OLLAMA
agent.OLLAMA = ""
ollama_asked.clear()
e = Engine()
check("without Ollama only the other engine's are there, and Ollama is never asked", names(go(agent.list_models, e)) == [M] and go(agent.host_status, e)["ollama"] is True and not ollama_asked, ollama_asked)
e.down = True
check("... and when that one is down, it says which", "other engine does not answer" in raised(agent.list_models, e, agent.RunError))
agent.OLLAMA = was

e = Engine()
r = go(row, e)
check("the Setup page has a line about it", r["state"] == "ok" and r["text"] == "Strata has qwen4-35b-a3b-q4, which keeps up to 128K in mind. It’s loaded.", r)
e.loaded = False
check("... also when it has put its model away", go(row, e)["text"].endswith("It loads when a job needs it."))
e.down = True
check("... and when it doesn't answer, which is never an alarm", go(row, e)["state"] == "none" and "http://e:8080" in go(row, e)["text"])
check("nothing like that is set up: no line, no model, no question", go(engine.rows, []) == [] and go(engine.models, []) == [] and go(engine.free, []) == [] and go(engine.look, []) == [])
check("... and a project that still has such a model is told so", "ENGINE_URL" in raised(lambda: engine.load(M), [], engine.Trouble))

# ---------------------------------------------------------------- the conversation on the wire
png = base64.b64encode(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 1280, 800)).decode()
talked = [{"role": "system", "content": "S"}, {"role": "user", "content": "Q"},
          {"role": "assistant", "content": "I look.", "thinking": "Hm.", "tool_calls": [
              {"id": "a1", "written": '{"n":  1}', "function": {"name": "one", "arguments": {"n": 1}}}, {"function": {"name": "two", "arguments": {"t": "ü"}}}]},
          {"role": "tool", "tool_name": "one", "content": "1"}, {"role": "tool", "tool_name": "two", "content": "2"},
          {"role": "user", "content": "[system] Screenshots:", "images": [png]}]
w = engine.written(talked)
check("thoughts go back with the turn they belong to", w[2]["reasoning_content"] == "Hm." and w[2]["content"] == "I look.", w[2])
check("a call goes back letter by letter as the model wrote it, or the engine reads everything after it again", w[2]["tool_calls"][0] == {"id": "a1", "type": "function", "function": {"name": "one", "arguments": '{"n":  1}'}}, w[2])
check("one from before (Ollama's, in the same talk) gets an id", w[2]["tool_calls"][1]["function"]["arguments"] == '{"t": "ü"}' and w[2]["tool_calls"][1]["id"] == w[4]["tool_call_id"] != "a1", w[2:5])
check("every result belongs to its call", w[3] == {"role": "tool", "content": "1", "name": "one", "tool_call_id": "a1"}, w[3])
check("pictures come before the words, as with Ollama", [p["type"] for p in w[5]["content"]] == ["image_url", "text"] and w[5]["content"][0]["image_url"]["url"] == "data:image/png;base64," + png, w[5])
check("what it got stays as it was", "written" in talked[2]["tool_calls"][0] and talked[5]["images"] == [png])


def answer(events, tools=None, e=None):
    e = e or Engine(say=[events])

    async def one():
        return [p async for p in engine.talk(M, talked[:2], tools)]
    return go(one, e), e


TOOLS = [{"type": "function", "function": {"name": "strings", "description": "d", "parameters": {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]}}}]
ps, e = answer([": keep-alive\n\n", thoughts("The user "), thoughts("asks."), words("It is"), words(" a pump."), END, OVER], TOOLS)
text = lambda k: "".join(p.get(k) or "" for p in ps)
check("thoughts and words arrive piece by piece", text("thinking") == "The user asks." and text("content") == "It is a pump." and len(ps) > 5, ps)
check("... and the numbers at the end", ps[-1]["done"]["prompt"] == 900 and ps[-1]["done"]["out"] == 100 and ps[-1]["done"]["read_tps"] == 1286.04 and ps[-1]["done"]["write_tps"] == 95.46, ps[-1])
b = e.asked[-1][1]
check("asked for with its own name, the tools and the numbers", b["model"] == M[1:] and b["tools"] == TOOLS and b["stream"] and b["stream_options"] == {"include_usage": True} and "temperature" not in b, b)
check("... and another seed each time, or a second try would be the first one again", b["seed"] > 0 and answer([words("x"), END])[1].asked[-1][1]["seed"] != b["seed"], b["seed"])
ps, e = answer([words("x"), {**END, "choices": [piece("stop")["choices"][0]], "timings": None}])
check("an engine without numbers of its own: no tools, no crash", ps[-1]["done"]["out"] == 100 and "tools" not in e.asked[-1][1], ps[-1])

ps, _ = answer([thoughts("Two at once."), call(0, "strings", "", "c1"), call(0, args='{"file": "a'), call(0, args='.bin"}'), call(1, "strings", '{"file":"b.bin"}', "c2"), {**END, "choices": [piece("tool_calls")["choices"][0]]}, OVER], TOOLS)
check("two calls in pieces are put together", [(c["id"], c["function"]["arguments"], c["written"]) for c in ps[-1]["tool_calls"]] == [("c1", {"file": "a.bin"}, '{"file": "a.bin"}'), ("c2", {"file": "b.bin"}, '{"file":"b.bin"}')], ps[-1])
ps, _ = answer([call(0, "strings", '{"file": ', "c1"), {**END, "choices": [piece("tool_calls")["choices"][0]]}], TOOLS)
check("arguments that are no JSON stay text, so the model is told", ps[-1]["tool_calls"][0]["function"]["arguments"] == '{"file": ', ps[-1])
ps, _ = answer([words("Let me see."), call(0, "strings", '{"file": "a', "c1"), {**END, "choices": [piece("length")["choices"][0]]}], TOOLS)
check("... but not one that was cut off at the end of its room", ps[-1]["tool_calls"] == [], ps[-1])
HIDDEN = "I need the register map.\n<tool_call>\n<function=svd>\n<parameter=chip>\nSTM32F103\n</parameter>\n<parameter=find>\nUSART\nBRR\n</parameter>\n</function>\n</tool_call>"
ps, _ = answer([words(HIDDEN[:60]), words(HIDDEN[60:]), END], TOOLS)
check("a tool that wasn't offered: the engine leaves the call in the answer, and it is found there", ps[-1]["tool_calls"] == [{"function": {"name": "svd", "arguments": {"chip": "STM32F103", "find": "USART\nBRR"}}}]
      and ps[-1]["left"] == "I need the register map.", ps[-1])
ps, _ = answer([words(HIDDEN), END])
check("... but not when no tools were offered at all: then it is the answer", ps[-1]["tool_calls"] == [] and ps[-1]["left"] is None, ps[-1])

one = lambda events: lambda: answer(events)
for what, events, kind, says in (
        ("an error in the middle", [words("It"), {"error": {"message": "failed to parse tool call"}}], engine.Glitch, "failed to parse tool call"),
        ("an error that is only text", [{"error": "bad token"}], engine.Glitch, "bad token"),
        ("its engine dies, and its server says so", [words("It"), {"error": {"message": "the engine stopped unexpectedly (killed by signal 9 (SIGKILL, Killed)): WARNING: 506 MiB", "type": "server_error"}}], engine.Gone, "stopped unexpectedly"),
        ("... or that it is starting again", [{"error": {"message": "the engine restarted while this request was running; it was not completed"}}], engine.Gone, "restarted"),
        ("the end never comes", [words("It is")], engine.Glitch, "ended early"),
        ("the room is full before it says anything", [thoughts("Hm"), piece("length")], engine.Glitch, "ran out of room"),
        ("something unreadable", ["data: {oops\n\n"], engine.Glitch, "unreadable"),
        ("the connection breaks", [words("It"), httpx.ReadError("gone")], engine.Gone, "gone"),
        ("busy or starting", httpx.Response(503, json={"error": {"message": "loading"}}), engine.Gone, "loading"),
        ("the conversation is too long", httpx.Response(400, json={"error": {"message": "the request exceeds the available context size"}}), engine.Trouble, "no longer fits"),
        ("the key is wrong", httpx.Response(401, json={"error": {"message": "invalid key"}}), engine.Trouble, "invalid key"),
        ("something else is wrong", httpx.Response(422, text="bad field"), engine.Trouble, "bad field"),
        ("an error of its own", httpx.Response(500, json={"error": "boom"}), engine.Glitch, "boom")):
    async def ask(ev=events):
        return [p async for p in engine.talk(M, talked[:2])]
    got = raised(ask, Engine(say=[events]), kind)
    check(f"{what}: {kind.__name__}", says in got and "instead" not in got, got)

# ---------------------------------------------------------------- loading and making room
e = Engine()
m = go(lambda: engine.load(M), e)
check("loaded already: nothing is asked of it", m["name"] == "Strata" and m["ctx"] == 131072 and not any(p == "/v1/chat/completions" for p, _, _ in e.asked), e.asked)
e = Engine(loaded=False)
m = go(lambda: engine.load(M), e)
asks = [b for p, b, _ in e.asked if p == "/v1/chat/completions"]
check("put away: one word makes it load", m["loaded"] and len(asks) == 1 and asks[0]["max_tokens"] == 1, asks)
e = Engine(loaded=False)
e.silent = True
m = go(lambda: engine.load(M), e)
check("one that answers but never says it has its model: asked for one word, and only once", m["loaded"] and sum(p == "/v1/chat/completions" for p, _, _ in e.asked) == 1, e.asked)
both = [Engine(), Engine(loaded=False, model="qwen4-uncensored-35b")]


async def stalls():
    """The server stands still while the second model loads, and neither engine answers in time. It happened on the live server."""
    await engine.look()
    for x in both:
        x.late = 5
    return await engine.load("@qwen4-uncensored-35b")


check("the whole server stands still while a model loads: that is waited for", go(stalls, both)["id"] == "qwen4-uncensored-35b" and both[1].loaded)
e = Engine()
e.late = 3
check("... also when nothing was heard from it before", go(lambda: engine.load(M), e)["loaded"] and not e.late)


async def goes_on():
    was, e.late = await engine.models(), 9
    engine.ALL[0].at = 0
    late = await engine.models()
    engine.ALL[0].at = engine.ALL[0].heard = 0
    return was == late and len(was) == 1, await engine.models()


e = Engine()
check("... and the menus keep its model meanwhile, but not for ever", go(goes_on, e) == (True, []))
e = Engine("llama")
e.starting = 6
check("still starting: it is waited for", go(lambda: engine.load(M), e)["loaded"] and e.starting == 0)
got = raised(lambda: engine.load("@other-7b"), Engine(), engine.Trouble)
check("it has another model now: said, and not answered by the wrong one", "now has qwen4-35b-a3b-q4, not other-7b" in got, got)

# two of them, each with a model of its own
U = "@qwen4-uncensored-35b"
both = [Engine(), Engine("llama", model=U[1:])]
ms = go(engine.models, both)
check("two engines: both models are in the menu", [(m["name"], m["engine"]) for m in ms] == [(M, "Strata"), (U, "llama.cpp")], ms)
both = [Engine(), Engine(loaded=False, model=U[1:], say=[[words("From the second."), END]])]


async def change():
    await engine.make_room(U)
    was = both[0].loaded, both[1].loaded
    return was, await engine.load(U)
was, m = go(change, both)
check("... one is loaded: it puts its model away before the other one loads", was == (False, False) and m["id"] == U[1:] and both[1].loaded, (was, m))


async def ask_second():
    await engine.look()
    return "".join([p.get("content") or "" async for p in engine.talk(U, [{"role": "user", "content": "Q"}])])
both[1].say = [[words("From the second."), END]]
check("... and a question goes to the one that has the model", go(ask_second, both) == "From the second." and not any(p == "/v1/chat/completions" for p, _, _ in both[0].asked))
both = [Engine(), Engine(model=U[1:])]
both[0].down = True
check("... one is down: the other's model works all the same", go(lambda: engine.load(U), both)["id"] == U[1:] and "doesn't answer at http://e:8080" in raised(lambda: engine.load(M), both, engine.Trouble))
e = Engine()
e.down = True
got = raised(lambda: engine.load(M), e, engine.Trouble)
check("it isn't running: said, with the address", "doesn't answer at http://e:8080" in got, got)
e = Engine(loaded=False)
e.loads = httpx.Response(500, json={"error": {"message": "CUDA out of memory"}})
got = raised(lambda: engine.load(M), e, engine.Trouble)
check("it can't load it: said, with its reason", "could not load qwen4-35b-a3b-q4: CUDA out of memory" in got, got)


def stop():
    raise agent.Cancelled()
e = Engine()
e.starting = 10 ** 6
check("stopped while it loads", "instead" not in raised(lambda: engine.load(M, stop), e, agent.Cancelled))

for kind, path, can in (("strata", "/unload", True), ("basalt", "/unload", True), ("llama", "/models/unload", False)):
    e = Engine(kind)
    got = go(engine.free, e)
    check(f"{kind}: asked to give its memory back" + ("" if can else ", but it can't"), got == ([] if can else ["llama.cpp"]) and path in [p for p, _, _ in e.asked] and e.loaded is not can, (got, [p for p, _, _ in e.asked]))
e = Engine(loaded=False)
check("nothing to give back: it isn't asked", go(engine.free, e) == [] and "/unload" not in [p for p, _, _ in e.asked])


# ---------------------------------------------------------------- whole jobs
async def both_ram():
    await engine.look()
    return [engine.ram(M), engine.ram(U)]


def job(e, model=M, ctx=256 * K):
    pid = db.ex("INSERT INTO projects(name,created,model,num_ctx) VALUES('x',?,?,?)", time.time(), model, ctx)
    db.project_dir(pid).mkdir(parents=True, exist_ok=True)
    rid = db.ex("INSERT INTO runs(project_id,prompt,model,num_ctx,status,created) VALUES(?,'What is it?',?,?,'queued',?)", pid, model, ctx, time.time())
    ollama_asked.clear()
    go(lambda: agent.run_agent(rid), e)
    return db.one("SELECT * FROM runs WHERE id=?", rid), db.q("SELECT kind, tool, content, meta FROM steps WHERE run_id=? ORDER BY id", rid)


notes = lambda steps: [s["content"] for s in steps if s["kind"] == "status"]
plain = agent.reflect
agent.reflect = lambda *a: was_sleep(0)
ollama_loaded[:] = ["big:35b"]
e = Engine(loaded=False, say=[
    [thoughts("First the files."), call(0, "list_files", "{}", "c1"), {**END, "choices": [piece("tool_calls")["choices"][0]]}, OVER],
    [thoughts("None."), words("It is a pump."), END, OVER]])
r, steps = job(e)
chats = [b for p, b, _ in e.asked if p == "/v1/chat/completions" and b.get("stream")]
check("a job with a tool, from the question to the answer", r["status"] == "done" and r["answer"] == "It is a pump." and [s["tool"] for s in steps if s["kind"] == "tool_result"] == ["list_files"], (r, steps))
check("... Ollama put its model away first: two don't fit", ollama_loaded == [] and ("/api/generate", {"model": "big:35b", "keep_alive": 0}) in ollama_asked, ollama_asked)
check("... and wasn't asked for anything else", not any(p in ("/api/chat", "/api/show") for p, _ in ollama_asked), ollama_asked)
check("... the second question has the thoughts, the call and its result", [m["role"] for m in chats[1]["messages"]] == ["system", "user", "assistant", "tool"] and chats[1]["messages"][2]["reasoning_content"] == "First the files."
      and chats[1]["messages"][2]["tool_calls"][0]["id"] == "c1" == chats[1]["messages"][3]["tool_call_id"], chats[1]["messages"][2:])
check("... it was started with less than the project asks for: the job goes by that", r["num_ctx"] == 131072 and any("started with 128K" in n and "256K" in n for n in notes(steps)), (r["num_ctx"], notes(steps)))
speeds = [json.loads(s["meta"]) for s in steps if s["kind"] == "thinking"]
check("... with its speed at every step", all(s["gen_tps"] == 95.5 and s["prefill_tps"] == 1286.0 and s["ctx_used"] == 1000 for s in speeds) and speeds, speeds)

def grumpy(r):
    if r.url.path == "/api/generate":
        raise httpx.ReadTimeout("slow")
    return calm(r)


calm, ollama = ollama, grumpy
ollama_loaded[:] = ["big:35b"]
check("... and when Ollama has trouble putting it away, the job goes on all the same", job(Engine(loaded=False))[0]["status"] == "done")
ollama = calm
ollama_loaded[:] = []

e = Engine(say=[[words(HIDDEN), END], [words("It is a pump."), END]])
r, steps = job(e, ctx=128 * K)
check("a tool that wasn't offered is added and run, as with Ollama", r["status"] == "done" and r["answer"] == "It is a pump." and any(s["kind"] in ("tool_result", "tool_error") and s["tool"] == "svd" for s in steps)
      and any(s["kind"] == "assistant" and s["content"] == "I need the register map." for s in steps), steps)
check("... with as much room as the project asks for, nothing is said about it", r["num_ctx"] == 128 * K and not any("started with" in n for n in notes(steps)), notes(steps))

e = Engine(say=[[thoughts("Hm"), words("It is a val"), httpx.ReadError("the engine ended")], [thoughts("Hm"), words("It is a pump."), END]])
r, steps = job(e)
check("it stops in the middle: the step begins again, and nothing of the half answer stays", r["status"] == "done" and r["answer"] == "It is a pump." and sum("stopped in the middle" in n for n in notes(steps)) == 1, (r, steps))
e = Engine(say=[[thoughts("Hm"), {"error": {"message": "the engine stopped unexpectedly (killed by signal 11 (SIGSEGV))", "type": "server_error"}}], [words("It is a pump."), END]])
r, steps = job(e)
sent = [b for p, b, _ in e.asked if p == "/v1/chat/completions"]
check("its engine dies and the server around it stays up: the same, and the model isn't told that it did something wrong", r["status"] == "done" and sum("stopped in the middle" in n for n in notes(steps)) == 1
      and not any("malformed" in n for n in notes(steps)) and len(sent) == 2 and sent[0]["messages"] == sent[1]["messages"], (notes(steps), [len(b["messages"]) for b in sent]))
e = Engine(say=[httpx.Response(503, json={"error": {"message": "the engine starts again"}})] * 9)
r, steps = job(e)
check("it keeps stopping: the job ends and says so in plain words", r["status"] == "failed" and "three times" in r["error"] and story.stopped("failed", r["error"])["text"].startswith("It stopped three times"), (r["error"], story.stopped("failed", r["error"])))
e = Engine(say=[[{"error": {"message": "unreadable call"}}], [words("It is a pump."), END]])
r, steps = job(e)
check("an answer that can't be read: the model is told and tries again", r["status"] == "done" and any("malformed" in n for n in notes(steps)), notes(steps))
e = Engine()
e.down = True
r, steps = job(e)
t = story.stopped("failed", r["error"])
check("it isn't running: the job says what to do", r["status"] == "failed" and t["text"] == "The other engine doesn’t answer at http://e:8080. Start it there, then ask again." and t["again"], t)

ollama_loaded[:] = []
e = Engine()
r, steps = job(e, "big:35b", 32 * K)
check("the next job uses Ollama: the other engine puts its model away first", r["status"] == "done" and r["answer"] == "It is a valve." and not e.loaded, (r, e.loaded))
ollama_loaded[:] = []
was_need, agent.ram_needed = agent.ram_needed, lambda *a: 1e15
r, steps = job(Engine("llama"), "big:35b", 32 * K)
check("one that can't: when the memory isn't enough, it says who holds it", r["status"] == "failed" and "llama.cpp still holds its model" in r["error"], r["error"])
agent.ram_needed = was_need
agent.asyncio.sleep = lambda s: was_sleep(0)
engine.GB[:], mem, agent.meminfo = [25.0], agent.meminfo, lambda: {"MemAvailable": 30 * 10 ** 9}
e = Engine(loaded=False)
r, steps = job(e)
t = story.stopped("failed", r["error"])
check("too little RAM for the other engine's model: it isn't loaded, and the job says how much is missing", r["status"] == "failed" and not e.loaded and t["text"] == "The model needs 31.0 GB of free memory, and 30.0 GB were free.", (r["error"], t))
e = Engine()
check("... but one that is loaded already is used", job(e)[0]["status"] == "done")
agent.meminfo = lambda: {"MemAvailable": 31 * 10 ** 9}
check("... and with enough it loads", job(Engine(loaded=False))[0]["status"] == "done")
two = [Engine(), Engine(loaded=False, model=U[1:])]
agent.meminfo = lambda: {"MemAvailable": (18 if two[0].loaded or two[1].loaded else 43) * 10 ** 9}
r, steps = job(two, U)
check("from one engine's model to the other's: the first gives its memory back before it is counted", r["status"] == "done" and not two[0].loaded and two[1].loaded, (r["error"], two[0].loaded))
r, steps = job(two, M)
check("... and back again", r["status"] == "done" and two[0].loaded and not two[1].loaded, r["error"])
check("the number in .env: one, several, with its unit, or a comment that slipped in", [engine.numbers(x) for x in ("25", "26, 28.1", "25 GB", "# RAM its model takes", "")] == [[25.0], [26.0, 28.1], [25.0], [], []])
engine.GB[:] = [26.0, 29.0]
agent.meminfo = lambda: {"MemAvailable": 33 * 10 ** 9}
two = [Engine(loaded=False), Engine(loaded=False, model=U[1:])]
was_up = job(two, M)[0]["status"]
r, steps = job(two, U)
check("each with a number of its own: the smaller one still fits beside a virtual machine, the bigger one doesn't", was_up == "done" and r["status"] == "failed" and "35.0 GB" in r["error"], (was_up, r["error"]))
engine.GB[:] = [25.0]
check("... and one number counts for both", "31.0 GB" not in str(job(two, M)[0]["error"]) and go(lambda: both_ram(), two) == [25.0, 25.0], go(lambda: both_ram(), two))
agent.meminfo = lambda: {"MemAvailable": 1}
engine.GB[:] = []
check("... without that number nothing is checked", job(Engine(loaded=False))[0]["status"] == "done")
agent.meminfo = mem
agent.asyncio.sleep = was_sleep
agent.OLLAMA = ""
r, steps = job(Engine(), "big:35b")
check("a project with one of Ollama's models, and no Ollama here", r["status"] == "failed" and "needs Ollama" in r["error"], r["error"])
check("... and says so in plain words", "isn’t here any more" in story.stopped("failed", r["error"])["text"], story.stopped("failed", r["error"]))
old = {n: db.ex("INSERT INTO projects(name,created,model,num_ctx) VALUES('p',0,?,131072)", n) for n in (M[1:], U[1:], "big:35b", M)}
now = lambda: {n: db.one("SELECT model FROM projects WHERE id=?", i)["model"] for n, i in old.items()}
late = Engine(model=U[1:])
late.down = True


async def waits(s):
    late.down = False       # the second one answers a little later
agent.asyncio.sleep = waits
go(agent.adopt, [Engine(), late])
check("... projects with a model that has moved go on with it, also when its engine starts later", now() == {M[1:]: M, U[1:]: U, "big:35b": "big:35b", M: M} and not late.down, now())
agent.asyncio.sleep = was_sleep
agent.OLLAMA = was
db.ex("UPDATE projects SET model=? WHERE id=?", M[1:], old[M[1:]])
go(agent.adopt, Engine())
check("... and next to Ollama nothing is moved", now()[M[1:]] == M[1:], now())

agent.reflect = plain
agent.memory.reflection_input = lambda rid: "what happened"
e = Engine(say=[[words("It is a pump."), END]])
r, steps = job(e)
b = e.asked[-1][1]
check("its notes for next time come from the same engine, without thinking", b.get("stream") is False and b["response_format"] == {"type": "json_object"} and b["chat_template_kwargs"] == {"enable_thinking": False}
      and not any("Could not save" in n for n in notes(steps)), (b, notes(steps)))


# ---------------------------------------------------------------- stopping
class Endless(Engine):
    def __call__(self, r):
        if r.url.path == "/v1/chat/completions" and json.loads(r.content).get("stream"):
            self.open = True

            async def go_on():
                while True:
                    yield b": keep-alive\n\n"       # it reads a long conversation: not a word yet
                    await was_sleep(0)

            async def hung_up(s):
                self.open = False
            return httpx.Response(200, stream=type("S", (httpx.AsyncByteStream,), {"__aiter__": lambda s: go_on(), "aclose": hung_up})())
        return super().__call__(r)


def stopped():
    e = Endless()
    pid = db.ex("INSERT INTO projects(name,created,model,num_ctx) VALUES('x',?,?,?)", time.time(), M, 128 * K)
    db.project_dir(pid).mkdir(parents=True, exist_ok=True)
    rid = db.ex("INSERT INTO runs(project_id,prompt,model,num_ctx,status,created) VALUES(?,'What?',?,?,'queued',?)", pid, M, 128 * K, time.time())

    async def both():
        t = asyncio.create_task(agent.run_agent(rid))
        while not getattr(e, "open", False):
            await was_sleep(0)
        agent.CANCEL.add(rid)
        await asyncio.wait_for(t, 20)
        return e.open
    return go(both, e), db.one("SELECT status FROM runs WHERE id=?", rid)["status"]


still, status = stopped()
check("Stop works while it reads, before the first word, and the engine hears of it", status == "cancelled" and still is False, (still, status))

# ---------------------------------------------------------------- other programs, Open WebUI for example (lend.py)
from fastapi import FastAPI  # noqa: E402

import lend  # noqa: E402

asyncio.sleep = lambda s: was_sleep(0)
outside = FastAPI()
outside.include_router(lend.router)
chat = lambda model=M[1:], **k: {"model": model, "messages": [{"role": "user", "content": "Hi"}], **k}


async def post(body, path="/v1/chat/completions"):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=outside), base_url="http://server:8095", timeout=30) as c:
        r = await (c.get(path) if body is None else c.post(path, json=body))
        return r.status_code, r.text


asks = lambda e: [b for p, b, _ in e.asked if p == "/v1/chat/completions"]
pair = [Engine(), Engine(loaded=False, model=U[1:])]
code, text = go(lambda: post(None, "/v1/models"), pair)
check("other programs see these models under their plain names, and none of Ollama's", code == 200 and [m["id"] for m in json.loads(text)["data"]] == [M[1:], U[1:]], text)
e = Engine(loaded=False, say=[[thoughts("Hm"), words("It is a pump."), END, OVER]])
code, text = go(lambda: post(chat(stream=True)), e)
check("a chat: the model is loaded for it, the line stays open meanwhile, then the answer comes as it is",
      code == 200 and text.startswith(": loading") and "It is a pump." in text and text.rstrip().endswith("[DONE]") and agent.LENT[M] == 0, (code, text[:400]))
check("... with new numbers to draw from, or the same answer would come again", asks(e)[-1]["model"] == M[1:] and asks(e)[-1]["seed"] > 0, asks(e)[-1])
e = Engine()
code, text = go(lambda: post(chat(seed=7)), e)
check("... in one piece, and with the numbers it brought itself", code == 200 and json.loads(text)["choices"] and asks(e)[-1]["seed"] == 7 and agent.LENT[M] == 0, (code, text))
check("a model nobody has here", go(lambda: post(chat("gpt-7")), Engine())[0] == 404)
check("no question at all", go(lambda: post([1]), Engine())[0] == 400)
e = Engine(say=[httpx.Response(400, json={"error": {"message": "the request exceeds the context"}})])
code, text = go(lambda: post(chat(stream=True)), e)
check("what the engine doesn't like is passed on", "exceeds the context" in text and agent.LENT[M] == 0, text)
run = db.ex("INSERT INTO runs(project_id,prompt,model,num_ctx,status,created) VALUES(?,'What?',?,?,'running',0)", db.one("SELECT id FROM projects")["id"], U, 128 * K)
pair = [Engine(loaded=False), Engine(model=U[1:])]
code, text = go(lambda: post(chat(stream=True)), pair)
check("a job works with the other model: the chat is told so, and the job keeps its model", code == 503 and "working with qwen4-uncensored-35b" in text and pair[1].loaded and not pair[0].loaded, (code, text))
check("... a chat with that same model goes through", go(lambda: post(chat(U[1:], stream=True)), pair)[0] == 200)
db.ex("DELETE FROM runs WHERE id=?", run)


class Slow(Engine):
    """Its answer isn't through before somebody says so"""
    on, open = False, True

    def __call__(self, r):
        if r.url.path == "/v1/chat/completions" and json.loads(r.content).get("stream"):
            async def parts():
                yield b'data: {"choices": [{"index": 0, "delta": {"content": "It is"}}]}\n\n'
                while not self.on:
                    await was_sleep(0)
                yield b"data: [DONE]\n\n"

            async def hung_up(s):
                self.open = False
            return httpx.Response(200, stream=type("S", (httpx.AsyncByteStream,), {"__aiter__": lambda s: parts(), "aclose": hung_up})())
        return super().__call__(r)


slow, other = Slow(), Engine(loaded=False, model=U[1:])


async def turns():
    talk = asyncio.create_task(post(chat(stream=True)))
    while not agent.LENT.get(M):
        await was_sleep(0)
    job = asyncio.create_task(agent.bring(U))
    for _ in range(200):
        await was_sleep(0)
    early = slow.loaded, job.done()
    slow.on = True
    await talk
    await job
    return early


early = go(turns, [slow, other])
check("a job needs another model while a chat is being answered: it waits for the end of that answer", early == (True, False) and not slow.loaded and other.loaded, (early, slow.loaded, other.loaded))


async def hangs_up(at):
    pieces = lend._pieces(M, chat(stream=True))
    async for p in pieces:
        if at in p:
            break
    await pieces.aclose()
    for _ in range(50):
        await was_sleep(0)
    return agent.LENT.get(M, 0), agent.LOADING.locked()


check("the other side hangs up while the model loads", go(lambda: hangs_up(b"loading"), Engine(loaded=False)) == (0, False))
slow = Slow()
check("... or in the middle of the answer: the engine stops too", go(lambda: hangs_up(b"It is"), slow) == (0, False) and not slow.open, slow.open)

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
