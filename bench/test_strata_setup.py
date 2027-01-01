"""Checks for host/strata.py, which sets up Strata as a second engine: what it accepts, what it writes, and that it leaves the rest alone.
Nothing is downloaded and no model is needed: Docker, the graphics card and Ollama are pretend ones.
docker run --rm --network none --tmpfs /tmp:mode=1777,exec -v <repo>/host:/host:ro -v <repo>/bench:/b:ro rebench:latest python3 /b/test_strata_setup.py"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path

if not Path("/host/strata.py").is_file():
    print("ok   host/strata.py isn't here, so there is nothing to check")
    raise SystemExit
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("strata_setup", "/host/strata.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
bad = 0
T = Path(tempfile.mkdtemp())
S.HERE, S.ENV = T, T / ".env"


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:700]}"), flush=True)


def says(f, *a):
    """What it ends with, or what it gives back"""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return f(*a)
    except SystemExit as e:
        return str(e)


# ---------------------------------------------------------------- the graphics card
cards = ""
docker_has = '{"nvidia":{},"runc":{}}'
docker_is = "29.1.0"
S.out = lambda *cmd: cards if cmd[0] == "nvidia-smi" else docker_has if cmd[1] == "info" else docker_is if cmd[1] == "version" else "ok"
cards = "0, NVIDIA GeForce RTX 3050, 8192, 8.6, 580.196.11\n1, NVIDIA GeForce GTX 1080 Ti, 11264, 6.1, 580.196.11"
check("takes the card that is new enough, not the old one beside it", says(S.card)["index"] == "0" and says(S.card)["gb"] == 8.0, says(S.card))
cards = "0, NVIDIA GeForce RTX 3060, 12288, 8.6, 580.1\n1, NVIDIA GeForce RTX 5090, 32607, 12.0, 580.1"
check("of two good ones the bigger one", says(S.card)["index"] == "1")
cards = "0, NVIDIA GeForce GTX 1080 Ti, 11264, 6.1, 580.196.11"
check("only an older card: says what it needs and what it found", "RTX 20" in says(S.card) and "GTX 1080 Ti" in says(S.card))
cards = "0, NVIDIA GeForce RTX 3060, 12288, 8.6, 550.10"
check("an old driver: says which one it needs", "550" in says(S.card) and "580" in says(S.card))
cards = ""
check("no NVIDIA card at all", "Found: none" in says(S.card))

# ---------------------------------------------------------------- the model file
blob = T / "sha256-abc"
blob.write_bytes(b"GGUF")
eyes = T / "sha256-eyes"
eyes.write_bytes(b"GGUF")
shown = {"model_info": {"general.architecture": "qwen4exp", "qwen4exp.expert_count": 256}, "capabilities": ["completion", "vision"], "modelfile": f"# made by ollama\nFROM {blob}\nFROM {eyes}\nRENDERER qwen4\n"}



class Answer(io.BytesIO):
    pass


asked = []
S.urllib.request.urlopen = lambda r, timeout=0: asked.append(json.loads(r.data)) or Answer(json.dumps(shown).encode())
check("finds the files Ollama already has, also the one it sees with", says(S.model_file, "qwen4:35b", "http://o") == (blob, eyes) and asked[-1] == {"model": "qwen4:35b"}, says(S.model_file, "qwen4:35b", "http://o"))
shown["capabilities"] = ["completion"]
check("... one that can't look at pictures", says(S.model_file, "qwen4:35b", "http://o") == (blob, None))
shown["model_info"]["general.architecture"] = "qwen35moe"
check("another kind of model: says that it only knows Qwen 4", "only knows that one" in says(S.model_file, "qwen3.5:35b", "http://o"))
shown["model_info"].update({"general.architecture": "qwen4exp", "qwen4exp.expert_count": 512})
check("... also its bigger sister with the same architecture", "only knows that one" in says(S.model_file, "flash-next", "http://o"))
shown["model_info"]["qwen4exp.expert_count"] = 256
plain = T / "models"; plain.mkdir()
(plain / "my-qwen4-35b.gguf").write_bytes(b"GGUF")
check("a model file by its name, without Ollama", says(S.model_file, str(plain / "my-qwen4-35b.gguf"), "http://o") == ((plain / "my-qwen4-35b.gguf").resolve(), None))
(plain / "mmproj-F16.gguf").write_bytes(b"GGUF")
check("... and the one it sees with lies next to it", says(S.model_file, str(plain / "my-qwen4-35b.gguf"), "http://o")[1].name == "mmproj-F16.gguf")
check("... one that isn't there", "isn't there" in says(S.model_file, str(plain / "nothing.gguf"), "http://o"))
(plain / "big-00001-of-00003.gguf").write_bytes(b"GGUF")
check("... one that comes in parts: says how to join them", "--merge" in says(S.model_file, str(plain / "big-00001-of-00003.gguf"), "http://o"))
blob.unlink()
check("a file that isn't on this computer", "can't see them" in says(S.model_file, "qwen4:35b", "http://o"))


def refuse(*a, **k):
    raise OSError("refused")


S.urllib.request.urlopen = refuse
check("Ollama isn't there: says what else there is", ".gguf file" in says(S.model_file, "qwen4:35b", "http://o"))
check("... but what an earlier setup kept is enough", says(S.model_file, "qwen4:35b", "http://o", ("kept", None)) == ("kept", None))

# ---------------------------------------------------------------- the download
packed = io.BytesIO()
with tarfile.open(fileobj=packed, mode="w:gz") as t:
    i = tarfile.TarInfo("strata"); i.size = 4
    t.addfile(i, io.BytesIO(b"ELF!"))
data = packed.getvalue()
S.FILES = {"control": ("c.tar.gz", len(data), hashlib.sha256(data).hexdigest()), "engine": ("e.tar.gz", len(data), hashlib.sha256(data).hexdigest())}
got = []
S.urllib.request.urlopen = lambda url, timeout=0: got.append(url) or Answer(data)
root = T / "strata"; root.mkdir()
says(S.fetch, root)
check("both files are fetched, checked and unpacked, and the packages are gone again", (root / "engine/strata").read_bytes() == b"ELF!" and (root / "control/strata").is_file() and len(got) == 2
      and all(u.startswith("https://github.com/Niko1221/Strata/releases/download/v") for u in got) and not list(root.glob("*.gz")), got)
says(S.fetch, root)
check("what is there already isn't fetched again", len(got) == 2)
(root / "engine/.checked").unlink()
S.urllib.request.urlopen = lambda url, timeout=0: Answer(data + b"x")
r = says(S.fetch, root)
check("a file with another checksum is thrown away, and nothing of it is unpacked", "checksum is different" in r and not list(root.glob("*.gz")), r)
evil = io.BytesIO()
with tarfile.open(fileobj=evil, mode="w:gz") as t:
    i = tarfile.TarInfo("../../outside"); i.size = 1
    t.addfile(i, io.BytesIO(b"x"))
S.FILES["engine"] = ("e.tar.gz", 1, hashlib.sha256(evil.getvalue()).hexdigest())
S.urllib.request.urlopen = lambda url, timeout=0: Answer(evil.getvalue())
try:
    S.fetch(root); r = "unpacked"
except Exception as e:
    r = type(e).__name__
check("... nor does anything land outside its folder", r == "OutsideDestinationError" and not (T.parent / "outside").exists(), r)

# ---------------------------------------------------------------- .env
S.ENV.write_text("SEARXNG_SECRET=s3cret\nCOMPOSE_PROFILES=vm\nVM_NAMES=box\n# mine\n")
S.env_lines({"ENGINE_URL": "http://rebench-strata:8080", "ENGINE_GB": "28"})
e = S.ENV.read_text().splitlines()
check("its lines go into .env, and everything else in it stays", e[0] == "SEARXNG_SECRET=s3cret" and "VM_NAMES=box" in e and "# mine" in e and "ENGINE_URL=http://rebench-strata:8080" in e, e)
check("... the virtual machines stay turned on", "COMPOSE_PROFILES=vm,strata" in e and sum(x.startswith("COMPOSE_PROFILES") for x in e) == 1, e)
S.env_lines({"ENGINE_URL": "http://rebench-strata:8080", "ENGINE_GB": "30"})
e = S.ENV.read_text().splitlines()
check("a second time doesn't double them", sum(x.startswith("ENGINE_GB") for x in e) == 1 and "ENGINE_GB=30" in e and "COMPOSE_PROFILES=vm,strata" in e, e)
S.env_lines(None)
check("taken out again, it is as before", sorted(S.ENV.read_text().split("\n")) == sorted("SEARXNG_SECRET=s3cret\nCOMPOSE_PROFILES=vm\nVM_NAMES=box\n# mine\n".split("\n")), S.ENV.read_text())
for quote in ("'", '"'):
    S.ENV.write_text(f"COMPOSE_PROFILES={quote}vm{quote}\nVM_NAMES={quote}box{quote}\n")
    S.env_lines({"ENGINE_URL": "x"})
    e = S.ENV.read_text().splitlines()
    check(f"the virtual machines' line in quotes ({quote}), as vm/setup.sh writes it", "COMPOSE_PROFILES=vm,strata" in e and f"VM_NAMES={quote}box{quote}" in e, e)
S.env_lines({"ENGINE_URL": "a,b", "STRATA_MODEL": "1", "STRATA_MODEL_2": "2"})
e = S.ENV.read_text().splitlines()
check("two models: both containers are turned on", "COMPOSE_PROFILES=vm,strata,strata2" in e and "STRATA_MODEL_2=2" in e, e)
S.env_lines({"ENGINE_URL": "a", "STRATA_MODEL": "1"})
e = S.ENV.read_text().splitlines()
check("... and back to one: the second is off again", "COMPOSE_PROFILES=vm,strata" in e and not any(x.startswith("STRATA_MODEL_2") for x in e), e)
S.ENV.unlink()
S.env_lines({"ENGINE_URL": "x"})
check("without a .env it makes one", S.ENV.read_text().splitlines() == ["COMPOSE_PROFILES=strata", "ENGINE_URL=x"], S.ENV.read_text())

# ---------------------------------------------------------------- the whole setup, with a pretend Docker
import argparse  # noqa: E402

S.ENV.write_text("SEARXNG_SECRET=s3cret\nCOMPOSE_PROFILES=vm\n")
files = {"qwen4:35b": T / "blob-a", "qwen4-u:35b": T / "blob-b"}
for f in files.values():
    f.write_bytes(b"GGUF")
S.card = lambda: {"index": "0", "name": "RTX 3050", "gb": 8.0, "cap": 8.6, "driver": 580}
ollama_gone = False
S.model_file = lambda m, o, left=None: left if ollama_gone else (files[m], eyes if m == "qwen4:35b" else None)
S.fetch = lambda r: [((r / n).mkdir(exist_ok=True), (r / n / ".checked").write_text(S.FILES[n][2])) for n in S.FILES]
ran = []


def tool(root, slot, model, *args):
    ran.append((slot, model.name, args[0]))
    w, size = root / slot, 24_500_000_000 if model.name == "blob-b" else 21_400_000_000
    if args[:2] == ("-c", S.LOOK):
        return json.dumps({"is": ["qwen4exp", 256] if "other" not in model.name else ["llama", None], "model": size, "table": 14 * 10 ** 9, "odd": model.name == "blob-b"})
    if args[:2] == ("-c", S.TABLE):
        ran[-1] = (slot, model.name, "table"); (w / "table.gguf").write_text("the same words in both")
    if args[0].endswith("split_gguf.py"):
        with open(w / "model.gguf", "wb") as f:
            f.truncate(size)        # as big as the real one, and it takes no room
    if args[0].endswith("iq_pack.py"):
        (w / "pack").mkdir(); (w / "pack/index.txt").write_text("x")
    if args[0].endswith("mtp_rt.py"):
        (w / "draft").mkdir(); (w / "draft/dense.bin").write_text("x")
    if args[:2] == ("-c", S.SETTINGS):
        (w / "strata.json").write_text(json.dumps({"keep": args[2], "model_name": args[5], "sees": args[6]}))
    return ""


S.tool = tool
S.shutil.disk_usage = lambda p: type("U", (), {"free": 10 ** 12})
ask = lambda *models, keep="128K": argparse.Namespace(dir=str(T / "here"), keep=keep, model=list(models), ollama="http://o", yes=True, ram="", only=False)
there = lambda slot: json.loads((T / "here" / slot / "strata.json").read_text())
machine, S.platform.machine = S.platform.machine, lambda: "aarch64"
check("another processor, for example an NVIDIA Spark: says at once where to look instead", "DGX_SPARK" in says(S.setup, ask("qwen4:35b")) and not (T / "here").exists())
S.platform.machine = lambda: "x86_64"
docker_has = '{"runc":{}}'
check("Docker without NVIDIA's toolkit: says what is missing, before anything is changed", "container toolkit" in says(S.setup, ask("qwen4:35b")) and not (T / "here").exists())
docker_has = '{"nvidia":{},"runc":{}}'
S.shutil.disk_usage = lambda p: type("U", (), {"free": 40e9})
before = S.ENV.read_text()
r = says(S.setup, ask("qwen4:35b"))
check("the disk would get too full: says so, and .env stays as it was", "at least 20 gb" in str(r).lower() and S.ENV.read_text() == before, r)
S.shutil.disk_usage = lambda p: type("U", (), {"free": 50e9})
check("... the lookup table counts too", "38.5 GB" in str(says(S.setup, ask("qwen4-u:35b"))), says(S.setup, ask("qwen4-u:35b")))
S.shutil.disk_usage = lambda p: type("U", (), {"free": 10 ** 12})
ran.clear()
r = says(S.setup, ask("qwen4:35b", "qwen4-u:35b", keep="256K"))
e = dict(x.split("=", 1) for x in S.ENV.read_text().splitlines())
check("two models are prepared, each in its own folder", r is None and {s for s, *_ in ran} == {"work", "work2"}
      and there("work2") == {"keep": "262144", "model_name": "qwen4-u:35b", "sees": "0"} and there("work")["sees"] == "1", (r, ran))
check("... each gets a copy in Strata's layout first, and the rest is made from that", [x[-1] for x in ran if x[0] == "work2"] == ["-c", "tools/qwen4_split_gguf.py", "table", "tools/iq_pack.py", "tools/qwen4_mtp_rt.py", "-c"], ran)
check("... and its lookup table only if the file needs that", not any(x[0] == "work" and x[-1] == "table" for x in ran) and not (T / "here/work/table.gguf").exists(), ran)
check("... and RE Bench is told both addresses", e["ENGINE_URL"] == "http://rebench-strata:8080,http://rebench-strata-2:8080" and e["STRATA_MODEL"].endswith("blob-a") and e["STRATA_MODEL_2"].endswith("here/work2/table.gguf") and e["STRATA_PICTURES"] == str(eyes) and "STRATA_PICTURES_2" not in e and e["COMPOSE_PROFILES"] == "vm,strata,strata2", e)
check("... and how much RAM each of them takes", e["ENGINE_GB"] == "28.2,31.3", e["ENGINE_GB"])
check("check finds everything", says(S.check, ask()) == "False", says(S.check, ask()))
ran.clear()
says(S.setup, ask("qwen4:35b"))
e = dict(x.split("=", 1) for x in S.ENV.read_text().splitlines())
check("once more with one of them: nothing is made again, and the other one is gone", [x[-1] for x in ran] == [S.SETTINGS] * 0 + ["-c"] and not (T / "here/work2").exists() and "STRATA_MODEL_2" not in e and "," not in e["ENGINE_URL"] and e["ENGINE_GB"] == "26.4", (ran, e))
check("it can't reach this computer either, where Docker knows how", e.get("ENGINE_NET") == "isolated", e)
docker_is = "27.5.1"
says(S.setup, ask("qwen4:35b"))
check("... and an older Docker isn't asked for what it doesn't know", "ENGINE_NET" not in S.ENV.read_text(), S.ENV.read_text())
docker_is = "29.1.0"
check("new projects keep their usual model, unless that is asked for", "DEFAULT_MODEL" not in e, e)
S.ENV.write_text(S.ENV.read_text() + "DEFAULT_MODEL=mine:7b\nOLLAMA_URL=http://other:11434\n")
says(S.setup, ask("qwen4:35b"))
check("... and what somebody set by hand stays", "DEFAULT_MODEL=mine:7b" in S.ENV.read_text() and "OLLAMA_URL=http://other:11434" in S.ENV.read_text(), S.ENV.read_text())
S.ENV.write_text(S.ENV.read_text().replace("DEFAULT_MODEL=mine:7b\nOLLAMA_URL=http://other:11434\n", ""))

# only Strata, and Ollama goes
only = lambda *models, **k: argparse.Namespace(**{**vars(ask(*models, **k)), "only": True})
ran.clear()
r = says(S.setup, only("qwen4:35b", "qwen4-u:35b"))
e = dict(x.split("=", 1) for x in S.ENV.read_text().splitlines())
H = T / "here"
check("only Strata: RE Bench doesn't ask Ollama any more, and new projects start with its first model", r is None and e["OLLAMA_URL"] == "" and e["DEFAULT_MODEL"] == "@qwen4:35b", (r, e))
check("... the one that was there already only gets what it lacked", [x[-1] for x in ran if x[0] == "work"] == ["-c", "table", "-c"], ran)
check("... nothing is read from Ollama's folder any more", e["STRATA_MODEL"] == str(H / "work/table.gguf") and e["STRATA_MODEL_2"] == str(H / "work2/table.gguf") and e["STRATA_PICTURES"] == str(H / "work/pictures.gguf"), e)
check("... and what both have in common is on the disk once", (H / "work/table.gguf").samefile(H / "work2/table.gguf"))
for f in files.values():
    f.unlink()
check("... with Ollama's files gone, check finds everything", says(S.check, ask()) == "False", says(S.check, ask()))
ollama_gone = True
ran.clear()
r = says(S.setup, only("qwen4:35b", "qwen4-u:35b", keep="256K"))
check("... and it can be set up again without Ollama, here with more to keep in mind", r is None and there("work") == {"keep": "262144", "model_name": "qwen4:35b", "sees": "1"} and there("work2")["keep"] == "262144"
      and [x[-1] for x in ran] == ["-c", "-c"], (r, ran))
ollama_gone = False
for f in files.values():
    f.write_bytes(b"GGUF")
says(S.setup, ask("qwen4:35b"))
e = S.ENV.read_text()
check("... and back next to Ollama: its lines are gone again", "OLLAMA_URL" not in e and "DEFAULT_MODEL" not in e, e)
files["other:7b"] = T / "other-blob"; files["other:7b"].write_bytes(b"GGUF")
r = says(S.setup, ask("other:7b"))
check("a file with another kind of model in it", "only knows that one" in str(r), r)
says(S.setup, ask("qwen4:35b"))
files["qwen4:35b"].unlink()
check("the model was deleted in Ollama: check says so", says(S.check, ask()) == "True")
check("three are too many", "Two models" in says(S.setup, ask("a", "b", "c")))
S.ENV.write_text("ENGINE_URL=http://host.docker.internal:8080\n")
files["qwen4:35b"].write_bytes(b"GGUF")
check("another engine in .env isn't overwritten", "Another engine is set" in says(S.setup, ask("qwen4:35b")) and "host.docker.internal" in S.ENV.read_text())
S.ENV.write_text("COMPOSE_PROFILES=vm,strata\nSTRATA_DIR=" + str(T / "here") + "\nENGINE_URL=http://rebench-strata:8080\nOLLAMA_URL=\nDEFAULT_MODEL=@qwen4:35b\n")
S.subprocess.run = lambda *a, **k: None
says(S.remove, ask())
check("remove takes its folder and its lines away, and nothing else", not (T / "here").exists() and S.ENV.read_text() == "COMPOSE_PROFILES=vm\n" and blob.parent.exists() and files["qwen4:35b"].exists(), S.ENV.read_text())

# ---------------------------------------------------------------- saying no
import builtins  # noqa: E402

builtins.input = lambda q="": "n"
check("no means no", "Nothing was changed" in says(S.sure, "Download it?", False))
builtins.input = lambda q="": "y"
check("yes means yes, and --yes doesn't ask", says(S.sure, "Download it?", False) is None and says(S.sure, "?", True) is None)
code = Path("/host/strata.py").read_text()
check("nothing in it needs sudo or switches the checks off", "sudo" not in code.replace("No sudo.", "") and "--privileged" not in code and 'network", "none"' in code)

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
