# Another engine than Ollama

RE Bench works with Ollama out of the box. Other engines can run the model too, next to Ollama or in its place: **llama.cpp**, **Strata**, **Basalt**,
or any other program that speaks OpenAI's chat interface. The tools, the rounds and the prompts stay the same; only the program that runs the
model changes.

| You want | Do this |
|---|---|
| Ollama | nothing, that's how RE Bench comes |
| Strata next to Ollama, and pick per project | `./host/strata.py setup`, see [Strata](#strata) |
| only Strata, no Ollama | `./host/strata.py setup --only` |
| llama.cpp, Basalt or something else | start it, then its address as below |

## Turn it on

`host/strata.py` does this part by itself. For any other engine, start it first (see below). Then put its address into `.env` next to `docker-compose.yml`:

```
ENGINE_URL=http://host.docker.internal:8080
# only if it wants a key:
ENGINE_KEY=
# GB of RAM its model takes, if it runs on the same computer:
ENGINE_GB=
```

and run `docker compose up -d`. Its model is now in the model menu, for example as "Qwen4 35B on Strata": under Options when you start
something, and later in the project's settings. Projects that don't pick it go on with Ollama. Setup > The server has a line about it.

- `host.docker.internal` is the computer RE Bench runs on. The engine has to listen there too, not only on `127.0.0.1`. In a network with other people,
  or on a server that can be reached from the internet, give it a key.
- Several engines: put their addresses behind each other with commas. They share `ENGINE_KEY`.
- With `ENGINE_GB` RE Bench looks before every load whether that much RAM is free plus the 6 GB it keeps for everything else, as it does for
  Ollama. With several engines it can be one number for each, in the same order and with commas between. Leave it empty when the engine runs on another computer.
- No Ollama at all? Add a line `OLLAMA_URL=` with nothing behind it.
- To use its model for new projects by itself, set `DEFAULT_MODEL` to its name with an `@` in front, for example `@qwen4-35b-a3b`.

## What RE Bench does with it

- **Only one big model at a time.** Before a job loads its model, every other engine is asked to put its own away, Ollama included. Strata and Basalt
  can do that, and so can llama.cpp when it manages several models. A llama.cpp that was started with one model keeps it until you stop
  it; RE Bench says so when the RAM isn't enough.
- **How much it keeps in mind is set where the engine is started.** A project that asks for more gets that much, and the run says so.
- **If the engine stops in the middle of a step**, the step begins again when the engine is back. After the third time the run ends and says why.
- **It never mixes models up.** If the engine holds another model than the one the project was set to, the run stops and says so.

## Which one?

| Engine | Graphics cards | Models | Tried here |
|---|---|---|---|
| Ollama | nearly any, or none | its library, GGUF files | yes, it's the default |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | nearly any, or none | GGUF files | yes, the one inside Ollama 0.40.22, started as a server of its own |
| [Strata](https://github.com/Niko1221/Strata) | NVIDIA from RTX 20 on, AMD from RX 6000 on, Intel Arc, Apple | the families it knows, also from a GGUF file | yes, 0.2.48: everything below |
| [Basalt](https://github.com/jesdga95/basalt) | NVIDIA RTX 50 as the main card | its own `.basalt` files | no, there is no such card here. It answers in the same form as Strata, and that is checked with a pretend one |

## Measured

On one server: an NVIDIA card of the RTX 20 series with 8 GB, a Xeon with 8 cores, 48 GB of RAM, and the same file of Qwen 4 35B in 4 bits for both. Most of the model doesn't fit on
this card, and that is where the two differ: Strata keeps the busiest parts of the model on the card and swaps them as it goes. How much there is to gain on a card that holds
the whole model was not measured.

| | Ollama 0.40.22 | Strata 0.2.48 |
|---|---|---|
| Writes, short conversation | 34 tokens a second | 95 to 105 |
| Writes, in a conversation of 41,600 tokens | 31 | 77 to 86 |
| Reads a long conversation | 321 | 1,286 |
| First word after a tool result, in that long conversation | 3.3 s | 1.3 s |
| RAM it holds while loaded | up to 30 GB, two thirds of it can be dropped at any time | about 25 GB, all of it firmly |
| With 256K instead of 128K | writes about half as fast | as fast as before, 2 to 3 GB more RAM |

An uncensored version of the same model in a file that is 10 % bigger writes 84 to 90 tokens a second, 65 to 68 in the long conversation, and reads 989.

**Is it as accurate?** Faster is easy when the numbers get rounder, so this was looked at closely. Both got the same words and said how likely they
found each next one:

- On two neutral texts (source code, a disassembly, English), 2,016 places: Strata predicts the word that really comes as well as Ollama does. The
  difference is 0.001 per word, and the margin of error 0.004.
- In conversations from 80 to 92,000 tokens, 1,748 places: both would write the same next word 95 % of the time, and where they differ it is
  nearly always a close call. Ollama compared with itself, once as it runs every day and once on other cards and in other portions, gives 96 %. It doesn't get worse in
  long conversations.
- In a listing of 228,000 tokens it found all five codes that were hidden between the beginning and the end (with 256K).
- Nine reverse-engineering tasks with known answers (the first nine in `bench/cases.json`), one run each, through RE Bench: Strata solved all nine, in 26 minutes altogether.
  Three of them also ran with Ollama's engine in the same version of RE Bench: 98, 81 and 125 seconds, against 64, 38 and 34 with Strata. Loading the model isn't
  in these times; it takes Strata about 55 seconds.

These numbers belong to this version, this model and this kind of card. Strata changes almost daily, and on the day this was written its version 0.2.48 had open reports
of wrong answers on computers with two equal cards (it then splits the model over both by itself). So the setup below uses one card and stays on the
version that was tried.

## Strata

`host/strata.py` sets it up with the model files Ollama already has. It needs an x86-64 computer and an NVIDIA card from RTX 20 on with driver 580 or newer, and knows Qwen 4 35B
and versions of it (an uncensored one, for example). On an NVIDIA Spark, set Strata up [as its own guide says](https://github.com/Niko1221/Strata/blob/main/docs/DGX_SPARK_LINUX.md)
and go on below at "set up in another way".

```bash
./host/strata.py setup                                            # next to Ollama: qwen4:35b-a3b-q4_K_M with 128K
./host/strata.py setup qwen4:35b-a3b-q4_K_M my-other-qwen4:35b    # two models; only one is in memory at a time
./host/strata.py setup --only                                     # only Strata, without Ollama
./host/strata.py setup --only ~/models/qwen4-35b-q4_k_m.gguf      # the same from a model file, if you never had Ollama
docker compose up -d --remove-orphans
```

`--keep 256K` lets it keep twice as much in mind.

**Only Strata.** With `--only` Strata gets copies of everything it needs, about as big as the model itself (what two models have in common is there once), and
RE Bench doesn't ask Ollama any more. Projects that used one of these models go on with it by themselves, new ones start with the first of them. When everything
works, you can remove Ollama and its models. Setup can be run again without it, for example to change `--keep`.

A model file has to be a GGUF of Qwen 4 35B in one piece. Strata finds the file that lets it see pictures if it lies next to it and its name begins with `mmproj`.
Tried with two files: the one from Ollama's library and an uncensored version. If another one doesn't work, an issue is welcome.

It tells you what it is about to do and asks. Then it downloads two files of Strata's release (832 MB) and compares them with known checksums, makes a copy of each
model in the layout Strata wants (22 to 38 GB, depending on how the file was made; no number in it is changed), and adds its lines to `.env`. No sudo. `check` looks whether everything is still there, `remove` takes it all
away again.

Each model runs in a container of its own that has no internet and sees only its own folder, one graphics card and the model file. With Docker 28 or newer it
can't reach the open ports of your server either, only RE Bench. The model is loaded when a job needs it and put away after half an hour without one.
Conversations stay in memory and aren't written to the disk. If the model can look at pictures in Ollama, it can here too.

**Strata set up in another way** (its own app, `strata launch`, another computer, another model) works too: put its address into `ENGINE_URL`. Two settings matter, in
the model's `strata-….json`:

- `"undeclared_tool_calls": "call"`. RE Bench offers the model only some of its tools at first and adds others when it asks for them. Without this, Strata
  keeps such a request to itself and the model never gets the tool.
- `"idle_unload_s": 1800`, so it gives the memory back when nothing runs.

It answers under `host.docker.internal` and under IP addresses. For another name add that to `"allowed_hosts"`, or set a key.

## Open WebUI and other programs

RE Bench passes the models of these engines on to other programs: OpenAI's chat interface at `http://YOUR-SERVER:8095/v1`, with any key. In Open WebUI that
goes into Admin Panel > Settings > Connections, as another OpenAI API. If it runs in Docker on the same server, the address is
`http://host.docker.internal:8095/v1`.

They come through RE Bench because only one big model fits into memory: it loads the one that is asked for, and says no while one of its own jobs works with
another one. Nothing of those chats is kept in RE Bench. Like its pages, this has no login: whoever can open RE Bench can use it. Ollama's models aren't offered here,
because Ollama can be asked directly.

## llama.cpp

Ollama runs its models with this same program, so don't expect it to be faster. It is for those who would rather do without Ollama, or want a model or a setting Ollama
doesn't offer.

```bash
llama-server -m qwen4-35b-a3b-q4_k_m.gguf --mmproj mmproj.gguf --alias qwen4-35b \
  --host 0.0.0.0 --port 8080 --api-key CHOOSE-ONE \
  -c 131072 -b 1024 -ub 1024 -ctk q8_0 -ctv q8_0 --min-p 0 \
  --spec-type draft-mtp --spec-draft-n-max 1
```

- `--alias` is the name in RE Bench's menu, `--mmproj` lets the model look at screenshots, `-c` is how much it keeps in mind.
- The last line makes Qwen 4 guess its next word ahead. Leave it out for a model that can't.
- Everything else is what was best on the server above. A bigger graphics card can take larger portions (`-ub 2048`), which read faster.
- The model has to be able to call tools, and its file has to bring the template for that. llama.cpp uses that template by itself.

## Basalt

Start it as its own guide says. So that RE Bench can reach it and it leaves room for others, `basalt_config.json` needs `"host": "0.0.0.0"` and `"lazy": true` under `server`, and
`"idle-unload": 1800` for the model. Start it with a key (`--api-key-file`) and put that into `ENGINE_KEY`.

Its main card has to be an RTX 50, so nobody here has run RE Bench with it yet. If you do, an issue with what you saw is welcome, also when everything worked.

## When something is wrong

| What you see | What it is |
|---|---|
| "The other engine doesn't answer at …" | It isn't running, or listens only on 127.0.0.1. Try it from RE Bench's side: `docker exec rebench sh -c 'curl -s $ENGINE_URL/health'` |
| "… refuses RE Bench: Host … is not allowed" | Strata doesn't know the name it's asked under, see above |
| "… now has X, not Y" | The engine was started with another model. Pick that one in the project's settings |
| "not enough free RAM" | Something else holds the memory, often a virtual machine. `ENGINE_GB` is what RE Bench goes by |
| The model never gets a tool it asks for | `undeclared_tool_calls`, see above |
| Another program hears "RE Bench is working with …" | One of your jobs uses the other model. Ask again when it is done, or pick the same one |

Code: `app/engine.py` (what goes over the wire), `app/agent.py` (everything around it), `app/lend.py` (other programs). Checks: `bench/test_engine.py`, `bench/test_strata_setup.py`.
