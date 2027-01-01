"""Other programs can chat with the same models, Open WebUI for example: OpenAI's chat interface at http://<this server>:8095/v1, with any key.

Only one big model fits into memory at a time. So they come through here instead of asking the engine themselves: RE Bench loads the model they
want, and says no while a job of its own works with another one. Ollama's models aren't offered, because Ollama can be asked directly.
Nothing of these chats is kept here."""
import asyncio
import json
import random

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

import agent
import engine

router = APIRouter()
NO_END = httpx.Timeout(None, connect=10)


def _error(why, code: int) -> dict:
    why = str(why)
    return {"error": {"message": why[:1].upper() + why[1:], "type": "server_error" if code >= 500 else "invalid_request_error", "code": code}}


def _no(why, code: int) -> JSONResponse:
    return JSONResponse(_error(why, code), code)


def _event(why, code: int) -> bytes:
    return b"data: " + json.dumps(_error(why, code)).encode() + b"\n\n"


@router.get("/v1/models")
async def models():
    return {"object": "list", "data": [{"id": m["name"][1:], "object": "model", "created": 0, "owned_by": m["engine"], "context_length": m["ctx"]} for m in await engine.models()]}


@router.post("/v1/chat/completions")
async def chat(request: Request):
    try:
        body = await request.json()
        model = "@" + str(body["model"]).lstrip("@")
    except (ValueError, KeyError, TypeError):
        return _no("this needs a JSON object with a model and messages", 400)
    if not await engine.about(model):
        return _no(f"there is no model {model[1:]} here. /v1/models lists those there are", 404)
    if why := agent.taken(model):
        return _no(why, 503)
    body = {"seed": random.randrange(1, 1 << 31), **body, "model": model[1:]}       # without one Strata gives the same answer again
    if body.get("stream"):
        return StreamingResponse(_pieces(model, body), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
    try:
        await agent.bring(model, lent=True)
    except (engine.Trouble, agent.RunError) as e:
        return _no(e, 503)
    try:
        r = await engine.client(model).post("/v1/chat/completions", json=body, timeout=NO_END)
        return Response(r.content, r.status_code, media_type="application/json")
    except httpx.HTTPError as e:
        return _no(f"the engine stopped in the middle ({type(e).__name__})", 502)
    finally:
        agent.LENT[model] -= 1


async def _pieces(model: str, body: dict):
    """The answer as it comes. While the model loads there are comments in between, so that the other side doesn't give up."""
    ready = asyncio.create_task(agent.bring(model, lent=True))
    try:
        while not ready.done():
            yield b": loading the model\n\n"
            await asyncio.wait([ready], timeout=5)
        ready.result()
        async with engine.client(model).stream("POST", "/v1/chat/completions", json=body, timeout=NO_END) as r:
            if r.status_code == 200:
                async for piece in r.aiter_bytes():
                    yield piece
            else:
                yield _event(engine.reason((await r.aread()).decode("utf-8", "replace")), r.status_code)
    except (engine.Trouble, agent.RunError) as e:
        yield _event(e, 503)
    except httpx.HTTPError as e:
        yield _event(f"the engine stopped in the middle ({type(e).__name__})", 502)
    finally:        # also when the other side hangs up
        if ready.done() and not ready.cancelled() and not ready.exception():
            agent.LENT[model] -= 1
        else:
            ready.cancel()
