"""Do the tools work on this computer's processor? For real, with small programs that are mostly made on the spot: decompiling, running, debugging and naming
what is in them, for AMD64 and ARM64. It checks the whole image, so run it in a new one. Needs no network and no model, takes a minute or two:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777,exec --tmpfs /tmp:mode=1777,exec -v <repo>/bench:/b:ro \\
  rebench:latest python3 /b/test_processors.py"""
import base64
import json
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, "/app")
import tools_impl as tools  # noqa: E402

bad, REAL = 0, tools.HERE


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[-900:]}"), flush=True)


def use(tool, **args):
    """-> (did it work, its answer), as the sandbox calls it"""
    job = Path(tempfile.mkdtemp(dir="/jobs"))
    (job / "out").mkdir(), (job / "work").mkdir()
    try:
        return True, tools.IMPL[tool](1, args, job / "out", job / "work")
    except tools.ToolError as e:
        return False, str(e)
    finally:
        shutil.rmtree(job, ignore_errors=True)


# ---------------------------------------------------------------- programs to try
P = tools.proj(1)
P.mkdir(parents=True, exist_ok=True)
(tools.STATE / "home").mkdir(parents=True, exist_ok=True)
C = """#include <stdio.h>
#include <string.h>
__attribute__((noinline)) int secret(const char *s) { return strcmp(s, "open sesame") == 0; }
int main(int c, char **v) { if (c > 1 && secret(v[1])) { puts("unlocked"); return 7; } puts("locked"); return 0; }
"""
GO = """package main

import ("fmt"; "runtime")

//go:noinline
func greetFromAfar(who string) string { return "hello from " + who }

func main() { fmt.Println(greetFromAfar(runtime.GOOS + "/" + runtime.GOARCH)) }
"""
# hello.c for AMD64 with the usual libraries, xz: an ARM64 computer has no compiler for it
PC = lzma.decompress(base64.b64decode(
    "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"
    "Wg=="))
(P / "pc").write_bytes(PC)
src = Path(tempfile.mkdtemp())
(src / "a.c").write_text(C), (src / "main.go").write_text(GO)
subprocess.run(["gcc", "-O1", "-o", P / "own", src / "a.c"], check=True)
subprocess.run(["aarch64-linux-gnu-gcc", "-O1", "-static", "-o", P / "arm", src / "a.c"], check=True)
for system, cpu, name in (("linux", "amd64", "go-amd64"), ("linux", "arm64", "go-arm64"), ("windows", "amd64", "go.exe")):
    subprocess.run(["go", "build", "-ldflags=-w", "-o", P / name, "main.go"], check=True, cwd=src,
                   env={**os.environ, "GOOS": system, "GOARCH": cpu, "CGO_ENABLED": "0", "HOME": "/tmp", "GOFLAGS": "-mod=mod", "GO111MODULE": "off", "GOTOOLCHAIN": "local"})
print(f"this computer: {REAL}")

# ---------------------------------------------------------------- does every tool start?
res = json.loads(tools.t_selftest(1, {}, None, None))
check(f"every tool starts ({len(res)})", all(r["ok"] for r in res), [r for r in res if not r["ok"]])
other = P / ("pc" if REAL == "arm64" else "go-arm64")
other.chmod(0o755)
r = tools._check("x", [[str(other)]])
check("a program for another processor is reported, and the check goes on", not r["ok"] and "can't be started here" in r["detail"], r)

# ---------------------------------------------------------------- reading programs
for name, what in (("own", "for this computer"), ("arm", "for ARM64"), ("pc", "for AMD64")):
    t0 = time.time()
    ok, t = use("decompile", path=name, function="secret" if name != "pc" else "main")
    check(f"decompile, a program {what} ({time.time() - t0:.0f} s)", ok and ("open sesame" if name != "pc" else "hello %s from amd64") in t, t)
for name in ("go-amd64", "go-arm64"):
    ok, t = use("goresym", path=name)
    check(f"goresym finds the functions in {name}", ok and "main.greetFromAfar" in t, t)
ok, t = use("capa", path="pc")
check("capa reads an AMD64 program", ok and "arch amd64" in t, t)
ok, t = use("floss", path="pc")
check("floss finds the text in it", ok and "from amd64" in t, t)
ok, t = use("file_info", path="own")
check("file_info, with Detect It Easy", ok and "GCC" in t.upper(), t)

# ---------------------------------------------------------------- running and debugging them
mine = {"amd64": "native", "arm64": "qemu-aarch64"} if REAL == "amd64" else {"amd64": "qemu-x86_64", "arm64": "native"}
ok, t = use("run", path="own", args=["open sesame"])
check("run, a program for this computer", ok and "runner: native" in t and "unlocked" in t and "exit code: 7" in t, t)
ok, t = use("run", path="arm", args=["nothing"])
check("run, one for ARM64", ok and f"runner: {mine['arm64']}" in t and "locked" in t, t)
ok, t = use("run", path="pc", args=["Spark"])
check("run, one for AMD64 that needs its libraries", ok and f"runner: {mine['amd64']}" in t and "hello Spark from amd64" in t, t)
for cpu in ("amd64", "arm64"):
    ok, t = use("run", path=f"go-{cpu}")
    check(f"run, a Go program for {cpu}", ok and f"runner: {mine[cpu]}" in t and f"hello from linux/{cpu}" in t, t)
ok, t = use("run", path="own", trace=True)
check("run with a trace of its system calls", ok and "locked" in t and "write(1" in t, t)
ok, t = use("gdb", path="own", commands=["break secret", "run 'open sesame'", "x/s " + ("$rdi" if REAL == "amd64" else "$x0"), "continue"])
check("gdb, a program for this computer", ok and "open sesame" in t.split("Breakpoint 1, ", 1)[-1] and "unlocked" in t, t)
ok, t = use("gdb", path="pc", commands=["starti", "info registers rip"])
check("gdb, one for AMD64", ok and "rip" in t and (REAL == "amd64" or "run by qemu-x86_64" in t), t)
ok, t = use("run", path="go.exe")
if REAL == "amd64":
    check("run, a Windows program", ok and "hello from windows/amd64" in t, t)
else:
    check("a Windows program: it says that this computer can't, and what to do instead", not ok and "ARM64 processor" in t and "decompile" in t, t)

# ---------------------------------------------------------------- on AMD64: the same decisions as on ARM64
if REAL == "amd64":
    tools.HERE = "arm64"
    ok, t = use("run", path="pc", args=["Spark"])
    check("as on ARM64: an AMD64 program runs under QEMU", ok and "runner: qemu-x86_64" in t and "hello Spark from amd64" in t, t)
    ok, t = use("gdb", path="pc", commands=["starti", "info registers rip"])
    check("... and in gdb", ok and "run by qemu-x86_64" in t and "rip" in t, t)
    check("... an ARM64 program runs as it is", tools.runner_for("ELF 64-bit LSB pie executable, ARM aarch64, version 1 (SYSV)") is None)
    ok, t = use("run", path="go.exe")
    check("... a Windows program can't, and it says so", not ok and "ARM64 processor" in t and "decompile" in t, t)
    tools.HERE = REAL

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
