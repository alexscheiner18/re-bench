"""Checks for bridge/rebench_bridge.py: typing into a console and knowing when its answer is complete.
Behind a pretend cable sits a real shell, so it needs no hardware, no network and no model:
docker run --rm --network none --tmpfs /tmp:mode=1777,exec -v <repo>/bench:/b:ro -v <repo>/bridge:/bridge:ro rebench:latest python3 /b/test_bridge.py"""
import importlib.util
import json
import os
import pty
import select
import shutil
import sys
import tempfile
import termios
import threading
import time
import tty
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

opened = lambda path: None


class Port:
    """What the bridge uses of pyserial, for a terminal: the app's image doesn't have pyserial"""
    def __init__(self, path, baudrate=115200, timeout=0.2):
        self.fd, self.timeout = os.open(path, os.O_RDWR | os.O_NOCTTY), timeout
        tty.setraw(self.fd)
        termios.tcflush(self.fd, termios.TCIFLUSH)      # like the real one: what came in while nobody listened is gone

    def read(self, n):
        out, end = b"", time.time() + self.timeout
        while len(out) < n and (left := end - time.time()) > 0:
            if select.select([self.fd], [], [], left)[0]:
                out += os.read(self.fd, n - len(out))
        return out

    def write(self, b):
        while b:
            b = b[os.write(self.fd, b):]

    flush = lambda self: None
    __enter__ = lambda self: self
    __exit__ = lambda self, *a: os.close(self.fd)


try:
    import serial
    print("with the real pyserial", serial.__version__)
except ImportError:
    serial = types.ModuleType("serial")
    serial.Serial, serial.SerialException = Port, OSError
    sys.modules["serial"] = serial
_open = serial.Serial


def _opening(path, *a, **kw):
    s = _open(path, *a, **kw)
    opened(path)
    return s


serial.Serial = _opening
home = Path(tempfile.mkdtemp())
(home / "config.json").write_text(json.dumps({"token": "x", "data_dir": str(home), "test_mode": True}))
os.environ["REBENCH_BRIDGE_CONFIG"] = str(home / "config.json")
where = next(p for p in (Path("/bridge"), Path(__file__).resolve().parents[1] / "bridge") if (p / "rebench_bridge.py").is_file())
spec = importlib.util.spec_from_file_location("rebench_bridge", where / "rebench_bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
bridge.GIVE_UP = bridge.UNSURE = 2.5        # instead of 10 and 5 seconds, so this doesn't take for ever

bad, lock = 0, threading.Lock()


def check(what, ok, more=""):
    global bad
    with lock:
        bad += not ok
        print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:500]!r}"), flush=True)


class Device:
    """A shell at its own terminal, and the cable to it"""
    def __init__(self, *argv, ps1="root@phone:~# ", **env):
        self.cable, self.end = pty.openpty()
        tty.setraw(self.end)
        self.path, self.hold = os.ttyname(self.end), False
        pid, self.term = pty.fork()
        if pid == 0:
            os.chdir("/tmp")
            os.execvpe(argv[0], argv, {"PATH": os.environ["PATH"], "TERM": "vt100", "HOME": "/tmp", "PS1": ps1, **env})
        threading.Thread(target=self._relay, daemon=True).start()
        time.sleep(0.5)

    def _relay(self):
        try:
            while True:
                r = select.select([self.cable] + ([] if self.hold else [self.term]), [], [], 0.05)[0]
                if self.cable in r:
                    os.write(self.term, os.read(self.cable, 4096))
                if self.term in r:
                    os.write(self.cable, os.read(self.term, 4096))
        except OSError:
            pass

    def job(self, op, **params):
        return bridge.Job(op, {"id": "serial:x", "kind": "serial", "path": self.path}, params, None)

    def _run(self, j, file):
        t = time.time()
        getattr(bridge, "op_" + j.op)(j, j.dev, j.params)
        return time.time() - t, (j.dir / file).read_bytes().decode("utf-8", "replace"), j.state["message"]

    def type(self, text, seconds=25):
        """(seconds it took, what came back, how the bridge puts it)"""
        took, all_, said = self._run(self.job("serial_send", data=text, seconds=seconds), "transcript.bin")
        self.before = all_.partition("--- sent ---\n")[0]
        return took, all_.partition("\n--- received ---\n")[2], said

    def listen(self, seconds):
        return self._run(self.job("serial_capture", seconds=seconds), "serial.bin")


BACK, NONE = "(the prompt is back)", "(no prompt seen)"


def everyday():
    d = Device("sh", "-i", ps1="root@phone:$PWD# ")
    t, got, said = d.type("echo hel''lo\\r")
    check("a quick command: it ends when the prompt is back, not after 25 s", t < 3 and "\nhello\r\n" in got and got.endswith("root@phone:/tmp# ") and BACK in said, (t, got, said))
    t, got, said = d.type("cd /\\r")
    check("a command without output too", t < 3 and BACK in said, (t, got, said))
    t, got, said = d.type("sleep 3; echo do''ne\\r")
    check("a command that works without a word is waited for", 3 <= t < 6 and "\ndone\r\n" in got and BACK in said, (t, got, said))
    t, got, said = d.type("sleep 3\\recho sec''ond\\r")
    check("two lines, the first one slow: the second one's output is there", 3 <= t < 7 and "# second\r\n" in got and BACK in said, (t, got, said))
    t, got, said = d.type("echo o''ne\\rsleep 3\\recho th''ree\\r")
    check("three lines, the middle one slow and silent", 3 <= t < 7 and "one\r\n" in got and "three\r\n" in got and BACK in said, (t, got, said))
    t, got, said = d.type("echo o''ne\\rcd /usr\\rcd /tmp\\recho fo''ur\\r")
    check("lines that change the folder, and with it the prompt", t < 3 and "four\r\n" in got and BACK in said, (t, got, said))
    t, got, said = d.type("sleep 4\\recho th''en\\r", 3)
    check("several lines and too little time: it says so", 2.9 < t < 4 and NONE in said, (t, got, said))
    t, got, said = d.listen(25)
    check("... and listening brings the rest", t < 4 and "then\r\n" in got and "the prompt is back" in said, (t, got, said))
    f = home / "typed.txt"
    t, got, said = d.type(f"cat > {f} <<'E'\\rline 1\\r> line 2\\r\\rline # 4\\rE\\r")
    check("a file typed line by line: done as soon as the last line is in", t < 4 and f.read_text() == "line 1\n> line 2\n\nline # 4\n" and BACK in said, (t, got, said))
    t, got, said = d.type("for i in 1 2 3; do\\necho n$i\\nsleep 1\\ndone\\n")
    check("a loop over several lines, with \\n as Enter", 3 <= t < 7 and "n3\r\n" in got and BACK in said, (t, got, said))


def stuck():
    d = Device("sh", "-i")
    d.type("\\r")
    t, got, said = d.type("sleep 600\\r", 3)
    check("a command that hangs: it waits as long as it was told to, and says there was no prompt", 2.9 < t < 4 and NONE in said, (t, got, said))
    t, got, said = d.type("echo nev''er\\r")
    check("the next one: still busy, so it doesn't wait the whole time again", 2.4 < t < 5 and "still busy" in said and "\nnever" not in got, (t, got, said))
    t, got, said = d.type("echo nev''er\\r")
    check("... and the one after it", 2.4 < t < 5 and "still busy" in said, (t, got, said))
    t, got, said = d.type("\\x03")
    check("Ctrl+C: the prompt is back at once", t < 3 and BACK in said and "never" not in got.replace("nev''er", ""), (t, got, said))
    t, got, said = d.type("echo fi''ne\\r")
    check("... everything as usual again, and what waited in line has not run", t < 3 and "\nfine\r\n" in got and "\nnever" not in got and BACK in said, (t, got, said))
    d.type("sleep 600\\r", 1)
    t, got, said = d.type("\\x03sleep 3; echo aft''er\\r")
    check("Ctrl+C and a new command in one go: it waits for the new one", 3 <= t < 7 and "# after\r\n" in got and BACK in said, (t, got, said))
    d.type("sleep 3; echo fir''st\\r", 1)
    t, got, said = d.type("echo sec''ond\\r")
    check("the first one ends while it waits: both answers", 1 < t < 6 and "first\r\n" in got and "second\r\n" in got and BACK in said, (t, got, said))


def looks():
    d = Device("sh", "-i")
    d.type("\\r")
    for what, cmd in (("a progress bar that stops for a moment", "printf '#####'; sleep 2.5; printf '##\\\\n'; echo en''d\\r"),
                      ("a line that isn't finished yet", "printf 'Starting network: '; sleep 2.5; echo en''d\\r"),
                      ("a percentage", "printf 'Copying 45%% '; sleep 2.5; echo en''d\\r"),
                      ("output with arrows and number signs", "printf 'a -> b\\\\n# note\\\\n'; sleep 2.5; echo en''d\\r")):
        t, got, said = d.type(cmd)
        check(f"{what} is no prompt", 2.5 <= t < 6 and "end\r\n" in got and BACK in said, (t, got, said))
    t, got, said = d.type("(sleep 0.4; printf '[  123.456789] usb 1-1: new device\\\\r\\\\n') & echo st''art\\r")
    check("a kernel message right behind the prompt doesn't hide it", t < 5 and "usb 1-1" in got and BACK in said, (t, got, said))


def others():
    for what, argv, ps1 in (("a router's prompt without a space", ("sh", "-i"), "Router(config)#"), ("U-Boot's", ("sh", "-i"), "=> "),
                            ("bash with colours", ("bash", "--norc", "--noprofile", "-i"), r"\[\e[32m\]root@phone\[\e[0m\]:\w\$ "),
                            ("busybox", ("busybox", "sh", "-i"), "/ # ")):
        if not shutil.which(argv[0]):
            print(f"     ({what}: {argv[0]} isn't in this image)")
            continue
        d = Device(*argv, ps1=ps1)
        d.type("\\r")
        r = [d.type("echo hel''lo\\r"), d.type("sleep 2; echo do''ne\\r")]
        check(f"{what}", r[0][0] < 3 and "hello\r\n" in r[0][1] and 2 <= r[1][0] < 5 and "done\r\n" in r[1][1] and all(BACK in x[2] for x in r), r)
    d = Device("sh", "-c", "stty -echo; while read x; do echo OK; done")
    t, got, said = d.type("AT\\r", 3)
    check("something without a prompt: all of the time, as before", 2.9 < t < 4 and got == "OK\r\n" and NONE in said, (t, got, said))


def rest():
    global opened
    d = Device("sh", "-i")
    d.type("\\r")
    t, got, said = d.type("echo ab''c", 2)
    check("typed without Enter: it stands there", 1.9 < t < 3 and got == "echo ab''c" and NONE in said, (t, got, said))
    t, got, said = d.type("\\r")
    check("... and runs with the next Enter", t < 3 and "\nabc\r\n" in got and BACK in said, (t, got, said))
    d.type("sleep 4; echo la''te\\r", 1)
    t, got, said = d.listen(25)
    check("listening to a command that still runs: until it is done", 1.5 < t < 6 and "late\r\n" in got and "the prompt is back" in said, (t, got, said))
    t, got, said = d.listen(2)
    check("listening otherwise: all of the time, as before", 1.9 < t < 3 and "captured 0 bytes in 2s" in said, (t, got, said))
    d.type("sleep 2\\r", 1)
    time.sleep(2)
    t, got, said = d.type("echo aga''in\\r")
    check("its prompt came while nobody listened: a short wait, and it says that it can't be sure", t < 6 and "\nagain\r\n" in got and "from before may still be running" in said, (t, got, said))
    t, got, said = d.type("echo ne''xt\\r")
    check("... only once", t < 3 and "\nnext\r\n" in got and BACK in said, (t, got, said))
    d.type("sleep 2; echo fin''ished\\r", 1)
    d.hold = True                                       # a phone on USB keeps its text until somebody listens again
    time.sleep(2)
    opened = lambda path: path == d.path and setattr(d, "hold", False)
    t, got, said = d.type("echo ne''w\\r")
    check("what came in before the typing is kept", "finished\r\n" in d.before and "had come in before" in said and "\nnew\r\n" in got and BACK in said and t < 3.5, (t, d.before, got, said))
    j = d.job("serial_send", data="sleep 600\\r", seconds=60)
    threading.Timer(1, lambda: setattr(j, "cancelled", True)).start()
    t = time.time()
    bridge.op_serial_send(j, j.dev, j.params)
    check("it can still be stopped in the middle", time.time() - t < 2.5, time.time() - t)
    check("while it waits it says for what", "waiting for the answer, at most 60 s" in said_while, said_while)


said_while, _log = [], bridge.Job.log
bridge.Job.log = lambda self, msg: (said_while.append(msg), _log(self, msg))[1]
with ThreadPoolExecutor(5) as pool:
    for f in [pool.submit(g) for g in (everyday, stuck, looks, others, rest)]:
        f.result()
shutil.rmtree(home, ignore_errors=True)
print("\nALL PASSED" if not bad else f"\n{bad} FAILED", flush=True)
os._exit(bool(bad))
