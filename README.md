# RE Bench

A workbench for taking programs, firmware and recordings apart, and for building small apps. It runs on your own
server, and so does the AI model that does the work: you drop a file, ask a question, and a local model goes at it with
Ghidra, radare2, binwalk and some fifty other tools. Every finding cites the tool output that proves it.

![A finished project: the answer on top, how it got there, and the findings with their proof beside it](docs/pictures/project.png)

## What you can do with it

- **Take things apart.** Programs for Linux, Windows and ARM, Go, .NET, Java and Android, packed Python programs, Electron,
  WebAssembly, router and chip firmware, disk images, network and logic-analyzer recordings, PDFs and photos.
- **Build an app.** A web page, a command-line tool, a small server or a Linux desktop program. The model tests what it
  makes, every change is kept as a version, and it can start from your own code. [More](docs/building-apps.md)
- **Plan it first, if you like.** Say what you have in mind in a few words; the model asks what it needs to know and writes
  the prompt for the job with you. [More](docs/plan-it.md)
- **Use real devices.** A small program on a spare laptop gives it serial consoles, flash chips, logic analyzers and drives.
  You can give each a name. Reading is free, every change asks you first. [More](docs/hardware-bridge.md)
- **Use a virtual machine.** It installs, clicks and types in a machine of your server. The state from before is saved, and
  you decide whether to go back to it. [More](docs/virtual-machines.md)
- **Let it remember.** After a job it writes down what it learned, and looks it up the next time. [More](docs/memory.md)

It works the same on a phone, and can send you a Discord message when a job is done or needs your OK.

<p>
<img src="docs/pictures/phone-home.png" width="32%" alt="Home on a phone: start something, see what is running and what has finished">
<img src="docs/pictures/phone-plan.png" width="32%" alt="Plan it on a phone: the model says what is hard and asks what it needs to know">
<img src="docs/pictures/phone-project.png" width="32%" alt="A project on a phone: the answer and how it got there">
</p>

The pictures are from real jobs of the model described below. The two files in them were made for this repository's benchmark.

## All the tools

The model has 54 tools. Behind them stand about 90 programs and libraries, and RE Bench brings nearly all of
them along.

| For | The model's tools | Programs behind them |
|---|---|---|
| Files and text | `list_files` `file_info` `read_file` `pdf_text` `strings` `hexdump` `search` `metadata` `diff` | file, Detect It Easy, ExifTool, Poppler, radiff2 |
| Programs | `r2` `decompile` `decompile_managed` `read_symbol` `gdb` `xrefs` `annotate` `capa` `floss` `goresym` `demangle` | Ghidra, radare2, GDB, jadx, ILSpy, pycdc, capa, FLOSS, GoReSym, WABT |
| Firmware and disks | `binwalk_scan` `extract` `entropy` `find_crypto` `disk` `svd` `yara` | binwalk, unblob, vmlinux-to-elf, 7-Zip, UPX, UEFIExtract, The Sleuth Kit, PhotoRec, YARA, register maps of 38 chips |
| Signals and network | `pcap` `sigrok` | tshark (Wireshark), sigrok |
| Hardware | `hw_devices` `hw_read` `hw_write` `hw_job` | ddrescue, smartmontools, flashrom, OpenOCD, pySerial, i2c-tools, adb |
| Virtual machine | `vm_run` `vm_copy` `vm_screen` `vm_reset` | libvirt |
| Building and running | `python` `run` `write_file` `edit_file` `manage_file` `deps_fetch` `app_test` `app_gui` `browser_test` | QEMU, Wine, Python, GCC, Go, Node.js, Java, .NET, GTK 4, Chromium, Volatility 3 |
| Web | `web_search` `web_read` | SearXNG |
| Notes and memory | `record_finding` `recall` `remember` `get_output` `tool_catalog` `load_tools` | SQLite |

[The full list](docs/tools.md) says what each one does, with versions and links. You can add your own, too.

## Read this before you install it

- **There is no login.** Whoever can open the page can use everything in it, connected devices and virtual machines
  included. Keep it in your home network or behind a VPN, and never forward its port. Until you say otherwise, only the
  server itself can open it. Docker opens ports past `ufw`, so don't count on that firewall here. Other websites can't use it
  through your browser (`app/door.py` sees to that).
- **It runs the files you give it**, in a container without network, with a read-only system and no special rights. That is
  good protection, not a perfect one, because containers share the server's kernel. For files you don't trust, turn on
  **Lock down the sandbox**, or let the model run them in a virtual machine.
- **What leaves your server:** files are never uploaded. With **Use the web** on (the default, a switch per project) the
  model can send search words to public search engines and read web pages. Building apps downloads libraries from PyPI, npm
  or the Go servers. Discord and MCP servers get something only if you connect them.
- **The model makes mistakes.** That is why findings come with proof. Look at it before you rely on one.
- **Take apart only what is yours, or what you have permission for.**

## What you need

- A Linux server with an x86-64 or an ARM64 processor (for example an NVIDIA Spark), systemd, Docker and its compose plugin.
  RE Bench was made and used on x86-64 with Ubuntu Server 26.04. Docker takes the right parts for your processor by itself.
  On ARM64 two things are missing: running Windows programs, and building Android apps.
- [Ollama](https://ollama.com), installed on the server itself, not in a container. Or [another engine](docs/engines.md):
  llama.cpp, Strata, Basalt.
- Memory for the model. The default, Qwen 4 35B, is a 36 GB file. It runs on a server with 48 GB of RAM and 12 GB of
  graphics memory, most of it on the processor, and writes about 30 tokens a second. [Smaller ones](#models) work too.
- About 60 GB of free disk: the model, 10 GB for the tools, and room to build and work.
- For **Lock down the sandbox**: Linux 6.12 or newer.

## Install

1. **Let RE Bench reach Ollama.** Normally Ollama only answers programs that run directly on the server, and RE Bench runs in a
   container. On the server:

   ```bash
   sudo systemctl edit ollama
   ```

   Add these two lines where it says so, save, and restart it with `sudo systemctl restart ollama`:

   ```ini
   [Service]
   Environment="OLLAMA_HOST=0.0.0.0:11434"
   ```

   **Ollama has no login either, and now your whole network can reach it,** so it needs a firewall in front of it. With `ufw`,
   this lets only containers in:

   ```bash
   sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp
   sudo ufw status
   ```

   If the second line says `inactive`, the firewall is off and **nothing is protected yet**. Before you turn it on, let
   SSH through, or you lock yourself out: `sudo ufw allow OpenSSH`, then `sudo ufw enable`. Other programs on this server that
   are used over the network then need a rule of their own, containers don't. To be sure, open
   `http://<address of this server>:11434` on another computer: it must not answer.

2. **Get the model:**

   ```bash
   ollama pull qwen4:35b-a3b-q4_K_M
   ```

3. **Get RE Bench** and make its settings file:

   ```bash
   git clone https://github.com/alexscheiner18/re-bench.git ~/rebench
   cd ~/rebench
   cp .env.example .env
   sed -i "s/^SEARXNG_SECRET=.*/SEARXNG_SECRET=$(openssl rand -hex 32)/" .env
   ```

4. **Open `.env`** and write the server's address in your home network after `REBENCH_ADDRESS=`, for example
   `192.168.1.10`. If your server has a different amount of memory or fewer processor threads, change those lines too.

5. **Start it:**

   ```bash
   docker compose up -d --build
   ```

   The first time this downloads and builds several gigabytes of tools, so it takes a while.

Now open `http://<that address>:8095`. Under **Setup**, press **Check all** to see that every tool works. To update later:
`cd ~/rebench && git pull && docker compose up -d --build`. Your projects are kept in Docker volumes.

If other things run on the same server, read [living together with the rest of the server](docs/server.md): how to limit
Ollama, and what RE Bench watches by itself.

## Models

You pick the model per project. Only one is loaded at a time.

| Model | Size | Notes |
|---|---|---|
| `qwen4:35b-a3b-q4_K_M` | 36 GB | The default. All results below are from this one |
| `qwen4-uncensored:35b-q4` | 39 GB | Qwen 4 without its refusals, made by [AtomicChat](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF). It isn't in Ollama's library: [how to get it](docs/uncensored-model.md) |
| `qwen3.5:35b-a3b-q4_K_M` | 22 GB | Older and smaller, for when memory is short |

Others from Ollama can be picked too, as long as they can call tools. Nobody has tried how well they do.

### Ollama or Strata? You choose

RE Bench comes with Ollama. [Strata](https://github.com/Niko1221/Strata) is another program that runs models, and much faster when the model is bigger than
your graphics card. It needs an NVIDIA card (RTX 20 or newer) for this script:

| You want | Do this |
|---|---|
| Ollama | nothing, it's the default |
| both, and pick per project | `./host/strata.py setup`, then `docker compose up -d` |
| only Strata, without Ollama | `./host/strata.py setup --only`, then `docker compose up -d` |

It takes the model Ollama already has, or a `.gguf` file if you never had Ollama. **llama.cpp**, **Basalt** and other programs with OpenAI's chat interface work
too: put their address into `ENGINE_URL` in `.env`.

Measured with an NVIDIA card of the RTX 20 series with 8 GB, where most of the model doesn't fit on the card, and the same 4-bit file for both:

| | Ollama | Strata |
|---|---|---|
| Writes | 31 to 34 tokens a second | 77 to 105 |
| Reads a long conversation | 321 | 1,286 |
| Keeps 256K in mind instead of 128K | about half as fast | as fast as before |
| Predicts the next word of a neutral text | the same | the same |

Open WebUI and other programs can use the models on Strata through RE Bench, at `http://YOUR-SERVER:8095/v1`.

How that was measured, what to look out for, and how to connect the others: [another engine](docs/engines.md).

## How good is it?

`bench/` has 24 tasks with known answers that the model never gets to see: 17 to take apart, 7 to build. Qwen 4 has solved all
of them, most within 2 to 30 minutes, but not every time: a password hidden in a small virtual processor in 9 of 10 runs, and
the settings of a chip's serial port only after four wrong answers and a better tool. [All results](bench/README.md)

Being able to test its own work is what makes the difference. Ten ordinary programming tasks, each checked with ten hidden
inputs: on its own the model got 4 right on the first try. The same tasks as projects in RE Bench: 9.

## More

- [How it works](docs/how-it-works.md), with a map of the code
- [Another engine than Ollama](docs/engines.md): llama.cpp, Strata, Basalt
- [All the tools](docs/tools.md), and how to add your own
- [The uncensored model](docs/uncensored-model.md)
- [What was built and what it taught us](docs/history.md): measurements that may help if you build something like this

## License

[MIT](LICENSE). That covers this repository. The programs the image downloads while it is built (Ghidra, radare2, binwalk,
Wine and many more) come from their makers and have licenses of their own.
