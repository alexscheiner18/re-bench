#!/usr/bin/env python3
"""Sets up Strata (https://github.com/Niko1221/Strata, MIT license) as an engine for RE Bench: next to Ollama, or in its place.

    host/strata.py setup [model] [second model] [--only] [--keep 128K] [--dir FOLDER]     downloads it, prepares the models, writes the settings
    host/strata.py check                     is everything there?
    host/strata.py remove                    takes all of it away again. Ollama and its models stay as they are

A model is the name of one that Ollama has, or a .gguf file. Without --only Strata comes next to Ollama and shares its big files. With --only it gets
copies of all it needs, and RE Bench doesn't ask Ollama any more: after that Ollama can go, or it never was there.
Two models are two containers. Only one of them has its model in memory at a time.

It needs an NVIDIA card from RTX 20 on with driver 580 or newer, Docker with NVIDIA's container toolkit, and the image rebench:latest.
Only Qwen 4 35B (and versions of it) is known to this script, because only that was tried: see docs/engines.md.

What it runs comes from one release and is compared with the checksums below before anything is unpacked. It runs in a container without
internet that sees its own folder, one graphics card and the model file, nothing else. With Docker 28 or newer it can't reach the open ports
of this computer either. No sudo."""
import argparse
import filecmp
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

RELEASE, BUILD = "v0.2.48", "0.1.100"
FILES = {"control": ("strata-control-0.1.100-linux-x86_64.tar.gz", 97513460, "6c1d3e57704e67c0ee0646996bb883c764f1bdb54a37b459924371fb970a90f8"),
         "engine": ("strata-q4-lite-0.1.100-linux-x86_64-cuda-cuda13.tar.gz", 734146560, "ae8024377b385de0308891b8dd99cb6ee920e7b3ed073f52de86cdcf63a2dcea")}
FROM = f"https://github.com/Niko1221/Strata/releases/download/{RELEASE}/"
HERE = Path(__file__).resolve().parent.parent
ENV = HERE / ".env"
IMAGE = "rebench:latest"
PORT = 8080
SLOTS = ("work", "work2")       # what was made for the first and the second model


def stop(text):
    sys.exit("\n" + text)


def out(*cmd) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def gb(n) -> str:
    return f"{n / 1e9:.1f} GB"


def sure(question, yes) -> None:
    print("\n" + question)
    if not yes and input("Go on? [y/N] ").strip().lower() not in ("y", "yes"):
        stop("Nothing was changed.")


# ---------------------------------------------------------------- what is there

def card() -> dict:
    """The NVIDIA card with the most memory that is new enough"""
    rows = []
    for ln in out("nvidia-smi", "--query-gpu=index,name,memory.total,compute_cap,driver_version", "--format=csv,noheader,nounits").splitlines():
        i, name, mem, cap, driver = [x.strip() for x in ln.split(",")]
        rows.append({"index": i, "name": name, "gb": int(mem) / 1024, "cap": float(cap), "driver": int(driver.split(".")[0])})
    good = [r for r in rows if r["cap"] >= 7.5 and r["gb"] >= 6]
    if not good:
        stop("Strata needs an NVIDIA card from RTX 20 on with 6 GB or more. Found: " + (", ".join(r["name"] for r in rows) or "none"))
    best = max(good, key=lambda r: r["gb"])
    if best["driver"] < 580:
        stop(f"The NVIDIA driver is {best['driver']}. This needs 580 or newer.")
    return best


def model_file(model: str, ollama: str, kept: tuple | None = None) -> tuple[Path, Path | None]:
    """The model's file, and the one that lets it see pictures, if it has one: where Ollama keeps them, or a file that was named. kept: what an earlier
    setup with --only left, for when Ollama is gone"""
    if model.endswith(".gguf"):
        file = Path(model).expanduser().resolve()
        if kept and not file.is_file():
            return kept
        if not file.is_file():
            stop(f"{file} isn't there.")
        if re.search(r"-\d{5}-of-\d{5}\.gguf$", file.name):
            stop("This is one part of a model that comes in several. Join them first, for example with: llama-gguf-split --merge")
        return file, next(iter(sorted(file.parent.glob("mmproj*.gguf"))), None)
    try:
        r = urllib.request.urlopen(urllib.request.Request(ollama + "/api/show", json.dumps({"model": model}).encode(), {"Content-Type": "application/json"}), timeout=20)
        d = json.loads(r.read())
    except Exception as e:
        if kept:
            return kept
        stop(f"Ollama doesn't know {model} ({e}). `ollama list` shows what it has. Without Ollama, name the model's .gguf file instead.")
    info = d.get("model_info") or {}        # Qwen 3.8 Flash-Next has the same architecture, but twice as many experts
    if info.get("general.architecture") != "qwen4exp" or info.get("qwen4exp.expert_count") != 256:
        stop(f"{model} is no Qwen 4. This script only knows that one; Strata's own `strata launch` knows more, see docs/engines.md.")
    files = [Path(f) for f in re.findall(r"(?m)^FROM (/\S+)$", d.get("modelfile") or "")]
    if not files or not all(f.is_file() for f in files[:2]):
        stop("Ollama keeps the files of this model where this computer can't see them" + (f": {files[0]}" if files else "."))
    return files[0], files[1] if len(files) > 1 and "vision" in (d.get("capabilities") or []) else None


def tool(root: Path, work: str, model: Path, *args):
    """One of Strata's own programs, in a container without internet"""
    cmd = ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=2g,mode=1777",
           "--user", f"{os.getuid()}:{os.getgid()}", "--cpu-shares", "256", "--memory", "12g", "-e", "HOME=/tmp",
           "-v", f"{root}/control:/opt/strata/control:ro", "-v", f"{root}/engine:/opt/strata/engine:ro", "-v", f"{root}/{work}:/opt/strata/work", "-v", f"{model if model.is_file() else '/dev/null'}:/model.gguf:ro",
           "-w", "/opt/strata/control", "--entrypoint", "/opt/strata/control/python/bin/python3", IMAGE, "-s", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        stop("Strata's tool ended with an error:\n" + (r.stdout + r.stderr)[-1500:])
    return r.stdout


# ---------------------------------------------------------------- the steps

def fetch(root: Path):
    for name, (file, size, sha) in FILES.items():
        target, mark = root / name, root / name / ".checked"
        if mark.is_file() and mark.read_text() == sha:
            continue
        print(f"Downloading {file} ({gb(size)}) ...", flush=True)
        pack, h = root / file, hashlib.sha256()
        with urllib.request.urlopen(FROM + file, timeout=60) as r, open(pack, "wb") as f:
            while block := r.read(1 << 20):
                f.write(block); h.update(block)
        if h.hexdigest() != sha:
            pack.unlink()
            stop(f"{file} is not the file this script knows (its checksum is different). It was thrown away.")
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir()
        with tarfile.open(pack) as t:
            t.extractall(target, filter="data")
        mark.write_text(sha)
        pack.unlink()


LOOK = """
import json, sys
sys.path.insert(0, "/opt/strata/control/tools")
from _paths import gguf_lib
g = gguf_lib(); r = g.GGUFReader("/model.gguf")
says = lambda k: r.fields[k].contents() if k in r.fields else None
print(json.dumps({"is": [says("general.architecture"), says("qwen4exp.expert_count")],
                  "model": sum(int(t.n_bytes) for t in r.tensors if not t.name.startswith(("per_layer_token_embd", "blk.40."))),
                  "table": sum(int(t.n_bytes) for t in r.tensors if t.name == "per_layer_token_embd.weight"),
                  "odd": any(len(t.shape) > 1 and int(t.shape[-1]) == 1 for t in r.tensors)}))
"""
TABLE = """
import sys
sys.path.insert(0, "/opt/strata/control/tools")
from _paths import gguf_lib
g = gguf_lib()
t = next(t for t in g.GGUFReader("/model.gguf").tensors if t.name == "per_layer_token_embd.weight")
w = g.GGUFWriter("/opt/strata/work/table.gguf", arch="qwen4exp")
w.add_tensor(t.name, t.data.reshape(-1, t.data.shape[-1]), raw_dtype=t.tensor_type)      # rows and bytes, without the empty dimensions
w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()
"""
SETTINGS = """
import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/strata/control")
from strata_control import qwen4_family as q
keep, vram, ram, name, sees = int(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3]), sys.argv[4], sys.argv[5] == "1"
W = Path("/opt/strata/work"); cut, table = str(W / "model.gguf"), W / "table.gguf"
profile = W / q.GGUF_PROFILE_FILE
q.ensure_gguf_profile(profile, backend="cuda")
args = q.gguf_engine_args(cut, str(table) if table.is_file() else "/model.gguf", pack=W / "pack", profile=profile, ctx=keep, kv="int8", vram_gb=vram, ram_gb=ram, backend="cuda", direct_native=False)
args += ["--conversation-cache-mib", "1024", "--conversation-spill-mib", "0"]      # conversations stay in RAM, and take little of it
see = {"vision": {"exe": "/opt/strata/engine/strata-vision", "mmproj": "/pictures.gguf", "model": cut,
                  "gpu": False, "max_tokens": 2048, "threads": 8}} if sees else {}         # on the processor, as Ollama does it here; a screen of 1920 x 1080 fits
if sees:
    args.append("--vision")
json.dump({
    **see,
    "exe": "/opt/strata/engine/strata", "args": args, "cwd": "/opt/strata/control", "tokenizer": str(W / "pack" / "tokenizer"), "lib_dirs": ["/opt/strata/engine"],
    "model_name": name, "arch": "qwen4exp_q4_lite", "log": "/tmp/engine.log", "env": {"CUDA_DEVICE_ORDER": "PCI_BUS_ID"},
    "qwen4_mtp": str(W / "draft"), "qwen4_mtp_mode": "on", "drafting": "mtp",       # it guesses its next words ahead and checks each of them
    "sampling": {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0},       # as its makers and Ollama set them
    "undeclared_tool_calls": "call",        # RE Bench offers only some of its tools and adds one when the model asks for it
    "allowed_hosts": ["rebench-strata", "rebench-strata-2"],        # the names RE Bench asks it under
    "lazy_load": True, "idle_unload_s": 1800        # nothing is in memory until a job needs it, nor half an hour after the last one
}, open(W / "strata.json", "w"), indent=1)
"""


def room(root: Path, need: float):
    free = shutil.disk_usage(root).free
    if free < need + 20e9:
        stop(f"This needs {gb(need)} for a copy of the model, and {gb(free)} are free. At least 20 GB should stay free.")


def kept(root: Path, slot: str, name: str) -> tuple | None:
    """What an earlier setup with --only left for this model. It needs nothing from outside."""
    work = root / slot
    try:
        same = json.loads((work / "strata.json").read_text())["model_name"] == name
    except (OSError, ValueError, KeyError, TypeError):
        return None
    eyes = work / "pictures.gguf"
    return (Path((work / "made-from").read_text()), eyes if eyes.is_file() else None) if same and (work / "table.gguf").is_file() else None


def once(root: Path, name: str):
    """Two versions of a model often have the same lookup table and the same eyes: then they are on the disk once."""
    a, b = (root / slot / name for slot in SLOTS)
    if a.is_file() and b.is_file() and not a.samefile(b) and filecmp.cmp(a, b, shallow=False):
        b.unlink()
        os.link(a, b)


def prepare(root: Path, slot: str, model: Path, name: str, keep: int, vram: float, eyes: Path | None, only: bool) -> dict:
    """-> GB of RAM the model takes while it is loaded, the file its big lookup table is read from, and the one it sees with"""
    work = root / slot
    done, table, own_eyes = work / "made-from", work / "table.gguf", work / "pictures.gguf"
    if not (done.is_file() and done.read_text() == str(model)):
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir()
        it = json.loads(tool(root, slot, model, "-c", LOOK))
        if it["is"] != ["qwen4exp", 256]:
            stop(f"{model} is no Qwen 4 35B. This script only knows that one.")
        size = it["model"]
        room(root, size + (it["table"] if only or it["odd"] else 0))
        # The engine wants some tables cut apart and no empty dimensions. Both files tried here needed that. It only moves numbers, none gets rounded.
        print(f"{name}: copying the model part of the file in the form Strata reads ({gb(size)}), a few minutes ...", flush=True)
        tool(root, slot, model, "tools/qwen4_split_gguf.py", "--gguf", "/model.gguf", "--out", "/opt/strata/work/model.gguf")
        if it["odd"]:       # files of some makers have such empty dimensions everywhere, and then the engine doesn't read its big lookup table from there either
            print(f"{name}: copying its lookup table too ({gb(it['table'])}), because of how this file was made ...", flush=True)
            tool(root, slot, model, "-c", TABLE)
        print(f"{name}: writing its index and the part that guesses ahead ...", flush=True)
        tool(root, slot, model, "tools/iq_pack.py", "--gguf", "/opt/strata/work/model.gguf", "--out", "/opt/strata/work/pack", "--compat-bf16")
        tool(root, slot, model, "tools/qwen4_mtp_rt.py", "--gguf", "/model.gguf", "--out", "/opt/strata/work/draft", "--experts", "native")
        done.write_text(str(model))
    if only and not table.is_file():
        size = json.loads(tool(root, slot, model, "-c", LOOK))["table"]
        room(root, size)
        print(f"{name}: copying its lookup table ({gb(size)}) ...", flush=True)
        tool(root, slot, model, "-c", TABLE)
    if only and eyes and not own_eyes.is_file():
        shutil.copyfile(eyes, own_eyes)
    if own_eyes.is_file():
        eyes = own_eyes
    for f in (table, own_eyes):
        once(root, f.name)
    ram = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) / 1024 ** 2
    tool(root, slot, model, "-c", SETTINGS, str(keep), str(vram), str(ram), name, str(int(bool(eyes))))
    ram = (work / "model.gguf").stat().st_size / 1e9 + 3.2 + 1.8 * keep / 131072        # measured with a model part of 21.4 GB: 25.3 GB with 128K, 28.2 with 256K when that is nearly full
    return {"ram": ram, "table": table if table.is_file() else model, "eyes": eyes}


def env_lines(new: dict | None):
    """Writes our lines into .env, or takes them out. Everything else in it stays."""
    keys = ("COMPOSE_PROFILES", "ENGINE_URL", "ENGINE_GB", "STRATA_DIR", "STRATA_MODEL", "STRATA_MODEL_2", "STRATA_PICTURES", "STRATA_PICTURES_2", "STRATA_GPU", "STRATA_USER", "ENGINE_NET")
    old = ENV.read_text().splitlines() if ENV.is_file() else []
    for k, ours in (("DEFAULT_MODEL", "DEFAULT_MODEL=@"), ("OLLAMA_URL", r"OLLAMA_URL=\s*$")):        # these two are only ours if --only wrote them
        if k in (new or {}) or any(re.match(ours, ln) for ln in old):
            keys += (k,)
    had = next((ln.split("=", 1)[1].strip().strip("'\"") for ln in old if ln.startswith("COMPOSE_PROFILES=")), "")      # vm/setup.sh writes it in quotes
    profiles = [p for p in had.split(",") if p and p not in ("strata", "strata2")] + (["strata"] if new else []) + (["strata2"] if new and "STRATA_MODEL_2" in new else [])
    kept = [ln for ln in old if not ln.startswith(tuple(k + "=" for k in keys))]
    add = ([f"COMPOSE_PROFILES={','.join(profiles)}"] if profiles else []) + [f"{k}={v}" for k, v in (new or {}).items()]
    ENV.write_text("\n".join(kept + add) + "\n")


def setup(a):
    if platform.machine() not in ("x86_64", "AMD64"):
        stop(f"This script brings Strata for x86-64, and this is {platform.machine()}. Strata has a package for the NVIDIA Spark too: set that up as its own guide says\n"
             "(https://github.com/Niko1221/Strata/blob/main/docs/DGX_SPARK_LINUX.md) and put its address into ENGINE_URL, see docs/engines.md.")
    root, gpu = Path(a.dir).expanduser().resolve(), card()
    keep = int(a.keep.upper().rstrip("K")) * 1024
    wanted = list(dict.fromkeys(a.model or ["qwen4:35b-a3b-q4_K_M"]))
    if len(wanted) > 2:
        stop("Two models at most.")
    names = [Path(m).stem if m.endswith(".gguf") else m for m in wanted]      # as they are called in the menus
    files = [model_file(m, a.ollama, kept(root, slot, name)) for m, slot, name in zip(wanted, SLOTS, names)]
    if not out("docker", "image", "inspect", IMAGE, "--format", "ok"):
        stop(f"The image {IMAGE} isn't there yet. Start RE Bench once with: docker compose up -d --build")
    if "nvidia" not in out("docker", "info", "--format", "{{json .}}").lower():
        stop("Docker can't give a container the graphics card yet. That takes NVIDIA's container toolkit:\n"
             "https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html")
    have = ENV.read_text() if ENV.is_file() else ""
    if re.search(r"(?m)^ENGINE_URL=(?!http://rebench-strata:)\S", have):
        stop("Another engine is set in .env (ENGINE_URL). Take that line out first if you want Strata in its place.")
    todo = sum(s for n, (_, s, sha) in FILES.items() if not ((root / n / ".checked").is_file() and (root / n / ".checked").read_text() == sha))
    sure(f"Strata {RELEASE[1:]} for {' and '.join(wanted)} on the {gpu['name']}, with {keep // 1024}K to keep in mind.\n"
         + (f"- Downloads {gb(todo)} from github.com/Niko1221/Strata.\n" if todo else "- It is downloaded already.\n")
         + f"- Puts it into {root}. That includes a copy of the model in Strata's layout (22 to 39 GB for each, depending on the file).\n- Adds its lines to {ENV}.\n"
         + ("- RE Bench uses only Strata from then on. Ollama isn't asked any more and can be removed.\n" if a.only else "") + "Nothing is started yet.", a.yes)
    root.mkdir(parents=True, exist_ok=True)
    fetch(root)
    made = [prepare(root, slot, file, name, keep, gpu["gb"], eyes, a.only) for slot, name, (file, eyes) in zip(SLOTS, names, files)]
    new = {"ENGINE_URL": ",".join(f"http://rebench-strata{n}:{PORT}" for n in ("", "-2")[:len(files)]), "ENGINE_GB": a.ram or ",".join(f"{math.ceil(m['ram'] * 10) / 10:g}" for m in made), "STRATA_DIR": root}
    for end, m in zip(("", "_2"), made):
        new.update({"STRATA_MODEL" + end: m["table"], **({"STRATA_PICTURES" + end: m["eyes"]} if m["eyes"] else {})})
    if len(files) < 2 and (root / SLOTS[1]).is_dir():     # there was a second one before
        shutil.rmtree(root / SLOTS[1])
    if a.only:
        new.update({"OLLAMA_URL": "", "DEFAULT_MODEL": "@" + names[0]})
    if int((re.match(r"\d+", out("docker", "version", "--format", "{{.Server.Version}}")) or ["0"])[0]) >= 28:
        new["ENGINE_NET"] = "isolated"      # its container can't reach this computer either, only RE Bench
    env_lines({**new, "STRATA_GPU": gpu["index"], "STRATA_USER": f"{os.getuid()}:{os.getgid()}"})
    print(f"\nReady. Start it while nothing is running in RE Bench:\n\n    cd {HERE} && docker compose up -d --remove-orphans\n\n"
          + ("Projects that used one of these models in Ollama go on with it on Strata by themselves. For others pick one in their settings." if a.only
             else "Then pick the model \"... on Strata\" under Options or in a project's settings. Projects you have keep their model until you change it there."))


def check(a):
    env = dict(ln.split("=", 1) for ln in (ENV.read_text().splitlines() if ENV.is_file() else []) if "=" in ln)
    if "STRATA_DIR" not in env:
        stop("Strata isn't set up here.")
    root, bad = Path(env["STRATA_DIR"]), []
    for n, (_, _, sha) in FILES.items():
        if not (root / n / ".checked").is_file() or (root / n / ".checked").read_text() != sha:
            bad.append(f"{root / n} is missing or from another version")
    files = [env[k] for k in ("STRATA_MODEL", "STRATA_MODEL_2") if k in env]
    for slot, file in zip(SLOTS, files):
        bad += [f"{root / slot / p} is missing" for p in ("strata.json", "pack/index.txt", "draft/dense.bin") if not (root / slot / p).is_file()]
        if not Path(file).is_file():
            bad.append(f"{file} is gone, and Strata reads its lookup table from there. Run setup again with a model that is there")
    print("\n".join("- " + b for b in bad) if bad else f"Everything is there: {root}, made from {' and '.join(files)}")
    sys.exit(bool(bad))


def remove(a):
    env = dict(ln.split("=", 1) for ln in (ENV.read_text().splitlines() if ENV.is_file() else []) if "=" in ln)
    root = Path(env.get("STRATA_DIR") or a.dir).expanduser().resolve()
    there = [root / n for n in ("control", "engine", *SLOTS) if (root / n).is_dir()]
    sure(f"This stops Strata, deletes {', '.join(map(str, there)) or 'nothing on the disk'} and takes its lines out of {ENV}. Ollama's models stay.", a.yes)
    subprocess.run(["docker", "rm", "-f", "rebench-strata", "rebench-strata-2"], capture_output=True)
    for p in there:
        shutil.rmtree(p)
    if root.is_dir() and not any(root.iterdir()):
        root.rmdir()
    env_lines(None)
    print(f"Done. So that RE Bench forgets it too: cd {HERE} && docker compose up -d")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["setup", "check", "remove"])
    ap.add_argument("model", nargs="*", help="one or two models: names in Ollama (default: qwen4:35b-a3b-q4_K_M) or .gguf files")
    ap.add_argument("--keep", default="128K", choices=["32K", "64K", "128K", "256K"], help="how much it can keep in mind")
    ap.add_argument("--dir", default="~/rebench-strata", help="where all of it goes")
    ap.add_argument("--ram", default="", help="GB of RAM that must be free for it, if not what the size of the model says (RE Bench looks before it loads)")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--only", action="store_true", help="only Strata, no Ollama: copies everything it needs, and new projects start with the (first) model")
    ap.add_argument("--yes", action="store_true", help="don't ask")
    a = ap.parse_args()
    {"setup": setup, "check": check, "remove": remove}[a.what](a)
