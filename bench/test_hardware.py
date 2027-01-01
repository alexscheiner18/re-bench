"""Checks for app/hardware.py: computers with hardware, the names you give their devices, and everywhere those names show.
With a pretend computer on this machine, so it needs no network, no hardware and no model:
docker run --rm --network none --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777 --tmpfs /tmp:mode=1777 -v <repo>/app:/app:ro \\
  -v <repo>/bench:/b:ro rebench:latest python3 /b/test_hardware.py"""
import asyncio
import hashlib
import json
import sys
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/app")
import httpx  # noqa: E402

import agent  # noqa: E402
import db  # noqa: E402  (needs an empty /data)
import hardware  # noqa: E402
import main  # noqa: E402
import pages  # noqa: E402
import registry  # noqa: E402
import story  # noqa: E402
import talk  # noqa: E402
import tools  # noqa: E402

bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"   -> {str(more)[:600]}"), flush=True)


# ---------------------------------------------------------------- a pretend computer with things plugged in
def port(name):
    return {"id": "serial:" + name, "kind": "serial", "label": name, "ops": ["serial_autobaud", "serial_capture", "serial_send"], "path": "/dev/serial/by-id/" + name}


phone = lambda kernel: port(f"usb-Linux_{kernel}_with_fe980000.usb_CDC_Composite_Gadget-if02")
ADAPTER = port("usb-FTDI_FT232R_USB_UART_A5028-if00-port0")
DISK = {"id": "block:ata-DISK_1", "kind": "block", "label": "DISK 128.0 GB (sata)", "protected": True, "why_protected": "in use: /", "ops": ["smart", "image"]}
plugged = [phone("6.12.0-rc1+"), ADAPTER, DISK]


jobs, console = {}, lambda raw: raw      # what was typed there, and what the pretend console gives back for it


class Desk(BaseHTTPRequestHandler):
    def do_POST(self):
        job = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        raw = job["params"]["data"].encode().decode("unicode_escape").encode("latin-1")
        got, id_ = console(raw), f"j{len(jobs)}"
        text = b"--- sent ---\n" + raw + b"\n--- received ---\n" + got
        jobs[id_] = job | {"id": id_, "status": "done", "message": f"sent {len(raw)} bytes, received {len(got)} bytes in 3 s", "text": text, "raw": raw,
                           "files": [{"name": "transcript.bin", "size": len(text), "sha256": hashlib.sha256(text).hexdigest()}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({k: v for k, v in jobs[id_].items() if k not in ("text", "raw")}).encode())

    def do_GET(self):
        if self.path.endswith("/files/transcript.bin"):
            self.send_response(200)
            self.end_headers()
            return self.wfile.write(jobs[self.path.split("/")[2]]["text"])
        ok = self.headers.get("Authorization") == "Bearer secret"
        body = {"/health": {"version": "1.0", "host": "desk", "test_mode": False, "allow_writes": True, "tools": {}, "free_bytes": 9}, "/devices": {"devices": plugged}}.get(self.path, {}) if ok else {"error": "wrong token"}
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    log_message = lambda *a: None


desk = ThreadingHTTPServer(("127.0.0.1", 0), Desk)
threading.Thread(target=desk.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{desk.server_port}"


async def _ask(method, path, **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost") as c:
        return await c.request(method, path, **kw)


go = lambda method, path, **body: asyncio.run(_ask(method, path, **({"json": body} if body else {})))
name = lambda device, text: go("PUT", "/api/hardware/name", device=device, name=text)
shown = lambda: {d["id"]: d["name"] for d in go("GET", "/api/hardware").json()["devices"]}
own = lambda d, computer="desk": f"{computer}/{d['id']}"

r = go("PUT", "/api/hardware/bridges/desk", url=URL, token="secret")
check("a computer with three devices, none has a name", r.status_code == 200 and shown() == {own(d): "" for d in plugged}, (r.text, shown()))
r = go("PUT", "/api/hardware/bridges/other", url=URL, token="wrong")
check("a wrong token shows as a problem, the rest still works", [b.get("error", "")[-11:] for b in r.json()["bridges"]] == ["", "wrong token"] and len(r.json()["devices"]) == 3, r.text)
go("DELETE", "/api/hardware/bridges/other")
check("its program is older than it could be: the page knows", go("GET", "/api/hardware").json()["bridges"][0]["old"] is True)
newest = Path("/bridge/rebench_bridge.py")
check("... and which one is the newest", not newest.is_file() or f'\nVERSION = "{hardware.BRIDGE}"\n' in newest.read_text(), hardware.BRIDGE)

# ---------------------------------------------------------------- a project that may use two of them, with a question that waits
P, A = own(plugged[0]), own(ADAPTER)
pid = db.ex("INSERT INTO projects(name,created,model,num_ctx) VALUES('Phone',?,'m',32768)", time.time())
go("PUT", f"/api/projects/{pid}/hardware", devices=[{"id": P, "label": plugged[0]["label"], "kind": "serial"}, {"id": A, "label": ADAPTER["label"], "kind": "serial"}])
rid = db.ex("INSERT INTO runs(project_id,prompt,model,num_ctx,status,created,started) VALUES(?,'x','m',32768,'running',?,?)", pid, time.time(), time.time())


def question(device, label):
    return db.ex("INSERT INTO approvals(run_id,project_id,op,device,params,risk,summary,status,scope,created) VALUES(?,?,'serial_send',?,?,'write',?,'pending','once',?)",
                 rid, pid, device, json.dumps({"data": "ls\\r", "baud": 115200}), f"WRITE: x\nDevice: {label}  ({device})\nModel's reason: to look", time.time())


q1, q2 = question(P, plugged[0]["label"]), question(A, ADAPTER["label"])
through = lambda aid: (next(x["facts"][0] for x in pages.asks() if x["id"] == aid), go("GET", f"/api/approvals/{aid}").json()["plain"]["facts"][0])
ticked = lambda: {d["id"]: d["name"] for d in go("GET", f"/api/projects/{pid}/hardware").json()["allowed"]}
told = lambda: (agent.system_prompt(pid), hardware.t_hw_devices(pid, rid), " ".join(talk._facts(pid)))      # what the model reads: a job, the list of devices, a plan

# without names, everything is as it always was
job, devices, plan = told()
L1, L2 = plugged[0]["label"], ADAPTER["label"]
check("no name: the model reads what it always did", f"through the hardware bridge: {A} ({L2}); {P} ({L1}). Start with hw_devices." in job and f"\n- {P}: {L1}\n" in devices and f"\n- {A}: {L2}\n" in devices
      and f"Real hardware the job may use: {L2}, {L1}." in plan, (job[:900], devices, plan))
check("no name: a question calls it what it is", through(q1) == ("Through Linux 6.12.0-rc1+ with fe980000.usb CDC Composite Gadget at 115200 baud. Nothing else is sent.",) * 2, through(q1))

# ---------------------------------------------------------------- giving a name
r = name(P, "Linux phone")
check("a name is saved", r.status_code == 200 and r.json() == {"name": "Linux phone"} and shown() == {P: "Linux phone", A: "", own(DISK): ""}, (r.text, shown()))
check("... the project shows it", ticked() == {P: "Linux phone", A: ""}, ticked())
check("... a question says it, with the exact id one click away", through(q1) == ("Through Linux phone at 115200 baud. Nothing else is sent.",) * 2 and P in go("GET", f"/api/approvals/{q1}").json()["plain"]["exact"], through(q1))
check("... and only for that device", through(q2) == ("Through FTDI FT232R USB UART at 115200 baud. Nothing else is sent.",) * 2, through(q2))
job, devices, plan = told()
knows = f'{L1}, which the user calls "Linux phone"'
check("... the model knows it in a job, in the list of devices and in a plan", f"{P} ({knows})" in job and f"- {P}: {knows}\n" in devices and knows in plan, (job[:900], devices, plan))
check("... and still calls the device by its id", f"- {A}: {L2}\n" in devices and hardware._check(pid, P, "serial_capture", {"read"})[1] == P, devices)

check("spaces, line breaks and hidden characters are tidied", [name(P, x).json()["name"] for x in ("  My \n\t phone ", "Good\u202eenohp\u0000", "Küche 2 📱")] == ["My phone", "Good enohp", "Küche 2 📱"])
check("a very long name is cut", name(P, "a" * 38 + " bcd").json()["name"] == "a" * 38 + " b" and name(P, "x" * 39 + " y").json()["name"] == "x" * 39)
check("two devices may have the same name", name(P, "Console").status_code == name(A, "Console").status_code == 200 and shown()[P] == shown()[A] == "Console", shown())
r = name("nowhere/serial:x", "Ghost"), name("serial:x", "Ghost")
check("a device of a computer that isn't there is refused", [x.status_code for x in r] == [400, 400] and "nowhere" in r[0].json()["detail"] and not db.one("SELECT 1 x FROM hw_names WHERE name='Ghost'"), [x.text for x in r])
check("broken requests too", go("PUT", "/api/hardware/name", name="x").status_code == 422)

# ---------------------------------------------------------------- it stays
name(P, "Linux phone"), name(A, "Router console")
for kernel in ("6.12.0-rc2+", "6.13.0", "6.13.0-my_own_build-00012-gabcdef-dirty"):
    plugged[0] = phone(kernel)
    check(f"a new kernel on the phone ({kernel}): the name stays", shown()[own(plugged[0])] == "Linux phone", shown())
try:
    hardware._check(pid, own(plugged[0]), "serial_capture", {"read"})
    check("... but the permission is for the exact device you ticked", False)
except hardware.HwError as e:
    check("... but the permission is for the exact device you ticked", "not allowed" in str(e), e)
check("... and the old one shows as not connected, by its name", f'- {P}: NOT CONNECTED right now ({knows})' in told()[1], told()[1])
other = own(port("usb-Linux_6.12.0_with_11200000.usb_CDC_Composite_Gadget-if02"))
check("another board with Linux doesn't get the name", hardware.name_of(other) == "" and hardware.name_of(own(plugged[0]).replace("-if02", "-if00")) == "")
check("an adapter's own number counts: another one of the same kind has no name", hardware.name_of(A.replace("A5028", "A5029")) == "" and hardware.name_of(A) == "Router console")
plugged[:] = [DISK]
check("unplugged: the project still says what it was", ticked() == {P: "Linux phone", A: "Router console"} and shown() == {own(DISK): ""}, (ticked(), shown()))
plugged[:] = [phone("6.12.0-rc1+"), ADAPTER, DISK]

r = go("PUT", "/api/hardware/bridges/desk", url=URL, name="bench")
P2, A2 = own(plugged[0], "bench"), own(ADAPTER, "bench")
check("the computer gets another name: the devices keep theirs, and the ticks", shown() == {P2: "Linux phone", A2: "Router console", own(DISK, "bench"): ""} and ticked() == {P2: "Linux phone", A2: "Router console"}, (shown(), ticked()))
go("DELETE", "/api/hardware/bridges/bench")
check("the computer is taken out", shown() == {})
go("PUT", "/api/hardware/bridges/bench", url=URL, token="secret")
check("... and added again: the names are still there", shown()[P2] == "Linux phone" and shown()[A2] == "Router console", shown())

# ---------------------------------------------------------------- taking it away
r = name(P2, "")
check("an empty name takes it away", r.json() == {"name": ""} and shown()[P2] == "" and shown()[A2] == "Router console" and ticked()[P2] == "", (r.text, shown()))
check("... the model reads what it always did", "which the user calls" not in told()[1].split(A2)[0] and f"({L1})" in told()[0], told()[1])
check("taking away what isn't there is fine", name(P2, "   ").json() == {"name": ""} and db.q("SELECT name FROM hw_names WHERE name NOT IN ('Router console')") == [], db.q("SELECT * FROM hw_names"))

# ---------------------------------------------------------------- typing into a console
CR = "\r"
cases = {"ls -l": "ls -l" + CR, "ls\\r": "ls\\r", "ls\n": "ls\n", "ls\\n": "ls\\n", "echo a\\necho b": "echo a\\necho b\n", "echo a\\recho b": "echo a\\recho b" + CR, "\\x03": "\\x03",
         "\\x03ls": "\\x03ls" + CR, "ls /us\\t": "ls /us\\t", "\\x1b[A": "\\x1b[A", "\\x01\\x03\\x00\\x0a\\xc5\\xcd": "\\x01\\x03\\x00\\x0a\\xc5\\xcd", " ": " ", "": "", "größe": "größe" + CR, "y": "y" + CR,
         "cd C:\\": "cd C:\\" + CR}
check("Enter is pressed after a command, and only where it belongs", {k: hardware.with_enter(k) for k in cases} == cases, {k: (hardware.with_enter(k), v) for k, v in cases.items() if hardware.with_enter(k) != v})
check("... and the model can decide it", [hardware.with_enter(*x) for x in (("ls", False), ("\\x1b[A", True), ("ls\\r", True))] == ["ls", "\\x1b[A" + CR, "ls\\r"])
schemas = tools.schemas(rid)
given = lambda **kw: registry.validate("hw_write", {"device": P2, "op": "serial_send", "reason": "x", "data": "ls", **kw}, schemas)
check("... also in words", [given(enter=x)["enter"] for x in ("false", "true", False)] == [False, True, False] and "enter" not in given(), given())

plugged[:] = [phone("6.12.0-rc1+"), ADAPTER, DISK]
out = []
ask = threading.Thread(target=lambda: out.append(hardware.t_hw_write(pid, rid, P2, "serial_send", reason="to look", data="uname -a", seconds=3)))
console = lambda raw: raw.replace(b"\r", b"\r\n") + b"Linux phone 6.12\r\nroot@phone:~# "
ask.start()
for _ in range(100):
    q = next((x for x in pages.asks(rid) if x["device"] == P2 and x["id"] > q2), None)
    if q:
        break
    time.sleep(0.05)
check("you are asked for exactly what is typed, Enter included", q and q["keys"] == [{"text": "uname -a"}, {"key": "Enter"}] and 'Text to send: "uname -a\\r"' in q["exact"] and not jobs, q)
go("POST", f"/api/approvals/{q['id']}", decision="approve", scope="run")
ask.join(20)
check("... and that is what goes out", [j["raw"] for j in jobs.values()] == [b"uname -a\r"] and out and "Linux phone 6.12" in out[0] and "TYPED TEXT" not in out[0], (jobs, out))


def types_(data, device=P2, **kw):
    return hardware.t_hw_write(pid, rid, device, "serial_send", reason="x", data=data, seconds=3, **kw)


note = lambda text: text.split("\n")[1]
answers, console = console, lambda raw: raw.replace(b"\r", b"\r\n")       # from here on the console shows what is typed and does nothing
r = [types_("uname -a") for _ in range(3)]
check("only the typed text came back: the model is told what that means", note(r[0]).startswith("ONLY THE TYPED TEXT CAME BACK, no output and no prompt. So this command, or one before it, is still running or hangs.")
      and "\\x03 (Ctrl+C)" in note(r[0]) and "transcript.bin" in r[0], r[0])
check("... the next times how often, and that nothing ran", all(note(x).startswith(f"AGAIN ONLY THE TYPED TEXT CAME BACK, {n} times in a row now. Nothing typed in the last 1 min has run.") for n, x in zip((2, 3), r[1:])), [note(x) for x in r])
check("... and you see it in the step", [story.line("hw_write", x) for x in r] == ["Only the typed text came back, no output and no prompt", *(f"Again only the typed text came back, {n} times in a row now" for n in (2, 3))], [story.line("hw_write", x) for x in r])
go("PUT", f"/api/projects/{pid}/hardware", auto_approve=True)
check("another console is counted by itself", note(types_("help", A2)).startswith("ONLY THE TYPED"))
console = lambda raw: b"\x1b[?2004l\r" + raw[:5] + b" \r" + raw[5:] + b"\n\x1b[0m"
r = types_("cat /proc/cpuinfo")
check("colours and a line that is wrapped make no difference", note(r).startswith("AGAIN ONLY THE TYPED"))
check("... and don't stand in what the model and you read, only in the file", "[?2004l" not in r and "[0m" not in r and b"\x1b[?2004l" in list(jobs.values())[-1]["text"], r)
console = lambda raw: b"^C\r\n"
r = types_("\\x03")
check("Ctrl+C without effect", note(r).startswith("CTRL+C BROUGHT NO PROMPT BACK") and story.line("hw_write", r) == "Ctrl+C brought no prompt back", r)
console = lambda raw: b"^C\r\nroot@phone:~# "
check("Ctrl+C that helped: nothing to say", "BROUGHT" not in types_("\\x03") and P2 not in hardware.ONLY_ECHO)
console = lambda raw: raw
r = types_("uname", enter=False)
check("typed without Enter: it says that nothing has run, and doesn't count it", "typed without Enter" in note(r) and P2 not in hardware.ONLY_ECHO and list(jobs.values())[-1]["raw"] == b"uname", r)
console = lambda raw: b""
r = types_("uname")
check("nothing at all came back", note(r).startswith("NOTHING CAME BACK, not even the typed text.") and story.line("hw_write", r) == "Nothing came back, not even the typed text", r)
console = answers
check("it answers again: as usual", "CAME BACK" not in types_("uname -a") and story.line("hw_write", types_("uname -a")) == "sent 9 bytes, received 42 bytes in 3 s", types_("uname -a"))

print("\nALL PASSED" if not bad else f"\n{bad} FAILED")
raise SystemExit(bool(bad))
