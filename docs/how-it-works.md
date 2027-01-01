# How it works

```
phone/PC ──► rebench (:8095)  ─────────────► Ollama on the server (:11434) ──► graphics card + processor
             pages + API + the loop that drives the model
             SQLite: projects, runs, steps, findings
                 │
                 ├──► rebench-sandbox   NO network · read-only system · project files read-only
                 │                      radare2 · Ghidra · binwalk · tshark · sigrok · yara · python · qemu · gdb ...
                 │                      (jobs go through the shared /jobs volume)
                 │
                 ├──► rebench-searxng   the search engine for "Use the web"
                 │
                 └──► rebench-vm        NO network · works the virtual machines you chose, through libvirt
                                        (only there once you connect one)
```

- **Its own loop** (`app/agent.py`). It talks straight to Ollama's tool-calling API, with no agent framework in between.
  [Another engine](engines.md) can run the model too.
- **Every tool runs in the sandbox** (`app/runner.py`, `app/tools_impl.py`). Even if a hostile file breaks a parser or is
  executed, it has no network and can't change your files.
- **Lockdown is a switch per project** (off by default, `app/lockdown.py`). Normally a program that is executed can read the
  whole data volume: other projects and the database. With lockdown on, the kernel (Landlock) limits every tool call to
  that project's files, and other processes and `/tmp` are cleared before and after it. If that can't be applied, the tool
  refuses to run. Turn it on before the first run of an untrusted file. It covers the sandbox only: memory, web lookup and
  MCP servers have their own switches or rules. It needs Landlock ABI 6 (Linux 6.12 or newer). Check: `bench/check_lockdown.py`.
- **A doorkeeper instead of a login** (`app/door.py`). Browsers send requests for every page that is open, so without it any
  website you visit could change things here. Changes are only taken from RE Bench's own pages, and it only answers under
  addresses and names of a home network. For a name of your own there is `REBENCH_HOSTS` in `.env`. It doesn't replace a login:
  whoever can open the page may use it. Check: `bench/test_door.py`.
- **Findings need evidence.** `record_finding` is refused unless it cites real tool results. The exported report shows each
  finding with the output that supports it.
- **Every step is visible.** Each step is saved and streamed live. The page says what it is doing right now ("Decompiling
  main"), how long that usually takes, and what it is thinking if you want to see it.
- **It keeps its reasoning.** What the model thought at each step stays in its conversation, and so do the pictures of a
  screen it looked at. When space gets short, older results are shortened first, then older thoughts.
- **You can tell it something while it works.** **Tell it now** reaches it before its next step, **Ask it after this** waits
  until the job is done. You never have to.
- **It minds its space.** Tool output over 6,000 characters is stored in full, and the model pages through it with
  `get_output`. At 80% of the context, or near the last round, it is told to write down its findings and finish. A job gets
  80 rounds, building an app 120. A round is one answer of the model and can hold several steps.
- **Exact math is done by programs.** The model is told to use `python` for any byte math, and to check a password or key it
  recovered by running the program before it records it. The first test showed why: it found everything correctly, then got
  two letters' case wrong doing XOR in its head.

## The pages

The same five on a PC (along the top) and on a phone (along the bottom). `Ctrl K` jumps to any project.

- **Home** starts things: **Take apart**, **Build an app** or **Plan it**. Below that: what runs now, what waits for your OK,
  and what finished while you were away.
- **Projects** lists everything. Deleted ones can be brought back for 14 days.
- **A project** opens with the answer. *How it got there* tells the run as a short story; every step opens in full, and
  *Full log* has all of it. Findings, files and hardware are beside it (on a phone: tabs).
- **Hardware** shows what is plugged in where, your virtual machines, and what was done with them.
- **Memory** has the notes it keeps from job to job.
- **Setup** has the alerts, the state of the server, the tools and the connected MCP servers.

The words come from `app/story.py`: it only reads what a run saved and never talks to the model.

## A map of the code

```
app/main.py        HTTP API, live events, downloads, report export
app/door.py        who may talk to it: keeps other websites out
app/agent.py       the loop, the connection to Ollama, the check for enough memory
app/engine.py      other engines than Ollama: llama.cpp, Strata, Basalt ... (docs/engines.md)
app/lend.py        lets other programs chat with their models, Open WebUI for example
app/tools.py       the tools as the model sees them, and who runs what
app/registry.py    which tools a run starts with, and the rest on demand
app/sandbox.py     the app's side of the sandbox
app/runner.py      the sandbox's side (job loop)
app/tools_impl.py  the tools themselves (run only in the sandbox)
app/lockdown.py    limits one project's tool calls to its own files
app/addons.py      tools you add in Setup
app/mcp_client.py  MCP servers: connection, safety rules, approvals
app/talk.py        "Plan it"
app/creator.py     building apps: kinds, versions, libraries, clean-room rebuilds
app/hardware.py    hardware bridges, approvals, the log
app/vm.py          virtual machines, RE Bench's side
app/web.py         web search and reading pages
app/memory.py      notes kept from job to job, and the search over earlier work
app/notify.py      Discord alerts
app/selfcheck.py   looks after RE Bench itself and its server: memory, limits, disk
app/story.py       a run in plain words: steps, story, headline, proof
app/pages.py       what each page shows, put together from the database
app/db.py          SQLite schema
app/static/        the pages: plain HTML, CSS and JavaScript, no build step
ghidra_scripts/    headless Ghidra: decompile, handlers in chip firmware, cross-references, names
bridge/            runs on another computer and works its hardware
vm/                the helper for virtual machines (its own container) and its setup script
host/              limits for Ollama (systemd)
bench/             the benchmark and all tests
```

## If you change something

- **The tests need no model and no network.** Each file in `bench/` that begins with `test_` says at the top how it is
  started; most follow this pattern:

  ```bash
  docker run --rm --network none --cap-drop ALL --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777,exec \
    --tmpfs /tmp:exec,mode=1777 -e HOME=/jobs -e PYTHONPATH=/app -v "$PWD/app:/app:ro" -v "$PWD/bench:/b:ro" \
    rebench:latest python3 /b/test_story.py
  ```

- **All requests of a run need the same Ollama options** (`options()` in `app/agent.py`). If one differs, Ollama loads the
  whole model again.
- **Don't change messages the model has already seen.** Ollama only reads what is new in a conversation. Change something
  early in it, and everything after that is read again, which can take minutes.
- **Leave `ghidra_scripts/DecompileDump.java` alone** unless you have to: its bytes are part of the key under which finished
  analyses are kept, so after a change all of them are done again.
