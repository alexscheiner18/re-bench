"""Hardware tools: RE Bench's side of the hardware bridge (bridge/rebench_bridge.py runs on the machine the
hardware is plugged into). The model gets four tools; everything that could change or disturb a device waits
for the user's click in the UI, and every operation is written to an audit log.

The model never talks to the bridge itself: these functions run in the app container, check that the device
is one the user ticked for this project, ask for approval where needed, and download results into the
project under hardware/."""
import base64
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

import httpx

import db

# op -> (risk, device kind, what it does). risk: read | caution (may disturb the device) | write (changes it)
OPS = {
    "smart": ("read", "block", "drive health (SMART / NVMe log)"),
    "image": ("read", "block", "image a whole drive with ddrescue (read-only access; bad areas retried)"),
    "host_info": ("read", "host", "inventory of the bridge machine: dmidecode, ACPI tables, PCI, USB, sensors"),
    "serial_autobaud": ("read", "serial", "listen at common baud rates and report which gives readable text"),
    "serial_capture": ("read", "serial", "record what a serial port sends (baud, seconds)"),
    "logic_capture": ("read", "logic", "logic analyzer capture to .sr (samplerate, samples or seconds, channels, trigger)"),
    "i2c_dump": ("read", "i2c", "read 256 registers of one I2C device (address)"),
    "spi_flash_read": ("read", "spi", "read a SPI flash chip (read twice and compared; chip= if ambiguous)"),
    "i2c_scan": ("caution", "i2c", "probe which I2C addresses answer (can upset some chips)"),
    "swd_regs": ("caution", "swd", "halt the CPU over SWD/JTAG, read registers, resume (target=<openocd target>)"),
    "swd_dump": ("caution", "swd", "halt the CPU and dump memory (target, address, length)"),
    "serial_send": ("write", "serial", "send text to a serial console and record the reply (data, baud, seconds)"),
    "spi_flash_write": ("write", "spi", "write an image to the flash chip (backup is read first; verified after)"),
    "swd_program": ("write", "swd", "program a microcontroller (target, address, file; backup first, verified)"),
    "android_info": ("read", "android", "model, Android version, CPU of a phone with USB debugging on"),
    "android_screenshot": ("read", "android", "screenshot of the phone's screen"),
    "apk_install": ("write", "android", "install an APK on the phone (file=out/dist/app.apk), launch it "
                    "(package=<name>), report crash logs and a screenshot"),
}
BRIDGE = "1.2"            # the newest version of bridge/rebench_bridge.py
WAIT_READ = 15 * 60       # a tool call waits this long for a job, then hands back a job id
APPROVAL_TIMEOUT = 30 * 60
MAX_WRITE_FILE = 64 << 20
PARAM_KEYS = ("baud", "seconds", "seconds_each", "samplerate", "samples", "channels", "trigger", "address",
              "length", "chip", "target", "retries", "data", "speed_khz", "package")


class HwError(Exception):
    pass


# ---------------------------------------------------------------- settings + bridge client

def get_setting(key: str, default: str = "") -> str:
    r = db.one("SELECT value FROM settings WHERE key=?", key)
    return r["value"] if r else default


def set_setting(key: str, value: str):
    db.ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
          key, value)


# Several bridges can be connected at once (a laptop on the bench, a desktop at the desk...). Each has a short
# name; the model and the project settings see devices as "<bridge>/<device>", e.g. "laptop/serial:ttyUSB0",
# and bridge job ids as "<bridge>/<job>".
NAME_RE = r"[a-z0-9][a-z0-9-]{0,23}"


def bridges() -> list[dict]:
    raw = get_setting("bridges")
    if raw:
        return json.loads(raw)
    url, tok = get_setting("bridge_url"), get_setting("bridge_token")
    if not url:
        return []
    # one-time move from the single-bridge settings: name it, and prefix the devices projects already allow
    bl = [{"name": "bridge1", "url": url, "token": tok}]
    _save_bridges(bl)
    for r in db.q("SELECT project_id, device FROM hw_allowed WHERE device NOT LIKE '%/%'"):
        db.ex("UPDATE OR IGNORE hw_allowed SET device=? WHERE project_id=? AND device=?",
              "bridge1/" + r["device"], r["project_id"], r["device"])
    return bl


def _save_bridges(bl: list[dict]):
    set_setting("bridges", json.dumps(bl))


def get_bridge(name: str) -> dict:
    for b in bridges():
        if b["name"] == name:
            return b
    names = ", ".join(b["name"] for b in bridges()) or "none set up"
    raise HwError(f"no hardware bridge called '{name}' (bridges: {names})")


def save_bridge(name: str, url: str, token: str | None, new_name: str | None = None) -> None:
    bl = bridges()
    new_name = new_name or name
    cur = next((b for b in bl if b["name"] == name), None)
    if new_name != name and any(b["name"] == new_name for b in bl):
        raise HwError(f"there is already a bridge called '{new_name}'")
    if cur is None:
        if not token:
            raise HwError("a new bridge needs its token (install.sh prints it)")
        bl.append({"name": new_name, "url": url, "token": token})
    else:
        cur.update(name=new_name, url=url, **({"token": token} if token else {}))
        if new_name != name:  # keep the projects' device ticks pointing at the renamed bridge
            for r in db.q("SELECT project_id, device FROM hw_allowed WHERE device LIKE ?", name + "/%"):
                db.ex("UPDATE OR IGNORE hw_allowed SET device=? WHERE project_id=? AND device=?",
                      new_name + r["device"][len(name):], r["project_id"], r["device"])
            for r in db.q("SELECT device FROM hw_names WHERE device LIKE ?", name + "/%"):  # and the names you gave
                db.ex("UPDATE OR REPLACE hw_names SET device=? WHERE device=?", new_name + r["device"][len(name):], r["device"])
    _save_bridges(bl)


def delete_bridge(name: str) -> None:
    _save_bridges([b for b in bridges() if b["name"] != name])


def configured() -> bool:
    return bool(bridges())


def split_id(full: str) -> tuple[str, str]:
    """'laptop/serial:ttyUSB0' -> ('laptop', 'serial:ttyUSB0'). An id without a bridge name is accepted
    when only one bridge is set up."""
    if "/" in full:
        b, d = full.split("/", 1)
        if any(x["name"] == b for x in bridges()):
            return b, d
    bl = bridges()
    if len(bl) == 1:
        return bl[0]["name"], full
    raise HwError(f"'{full}' does not say which bridge it is on; use the full id from hw_devices "
                  "(<bridge>/<device>)")


def _client(name: str, timeout=30) -> httpx.Client:
    b = get_bridge(name)
    return httpx.Client(base_url=b["url"].rstrip("/"), timeout=httpx.Timeout(timeout, connect=5),
                        headers={"Authorization": "Bearer " + b["token"]})


def bridge(name: str, method: str, path: str, body: dict | None = None, timeout=30) -> dict:
    try:
        with _client(name, timeout) as c:
            r = c.request(method, path, json=body)
    except httpx.HTTPError as e:
        raise HwError(f"hardware bridge '{name}' ({get_bridge(name)['url']}) is not reachable "
                      f"({type(e).__name__}); is that machine on and rebench-bridge running?")
    try:
        d = r.json()
    except ValueError:
        raise HwError(f"bridge '{name}' answered HTTP {r.status_code} without JSON")
    if r.status_code != 200:
        raise HwError(f"bridge '{name}': " + (d.get("error") or f"HTTP {r.status_code}"))
    return d


def status_all(timeout=8) -> list[dict]:
    """Health and devices of every bridge, asked in parallel so one machine being off does not slow the rest.
    Device ids come back with their bridge prefix."""
    from concurrent.futures import ThreadPoolExecutor

    def one_bridge(b):
        out = {"name": b["name"], "url": b["url"], "token_set": bool(b.get("token"))}
        try:
            out["health"] = bridge(b["name"], "GET", "/health", timeout=timeout)
            number = lambda v: [int(x) for x in re.findall(r"\d+", str(v))]
            out["old"] = number(out["health"].get("version")) < number(BRIDGE)
            devs = bridge(b["name"], "GET", "/devices", timeout=timeout)["devices"]
            out["devices"] = _named([{**d, "id": f"{b['name']}/{d['id']}", "bridge": b["name"]} for d in devs])
        except HwError as e:
            out["error"] = str(e)
        return out

    bl = bridges()
    if not bl:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(bl))) as ex:
        return list(ex.map(one_bridge, bl))


# ---------------------------------------------------------------- names the user gives devices

def _name_key(full: str) -> str:
    """What a name hangs on: the device's id. A phone or board that runs Linux has its kernel's version in there, which
    changes with every update, so that part doesn't count."""
    return re.sub(r"(?<=/serial:usb-Linux_).+?(?=_with_)", "", full)


def name_of(full: str) -> str:
    """What the user calls this device, or ""."""
    r = db.one("SELECT name FROM hw_names WHERE device=?", _name_key(full))
    return r["name"] if r else ""


def _named(devices: list[dict]) -> list[dict]:
    names = {r["device"]: r["name"] for r in db.q("SELECT device, name FROM hw_names")}
    return [{**d, "name": names.get(_name_key(d["id"]), "")} for d in devices]


def set_name(full: str, name: str) -> str:
    """Save it, for every page and for the model. An empty name takes it away. -> the name as it was saved."""
    computer = full.split("/", 1)[0]
    if computer not in {b["name"] for b in bridges()}:
        raise HwError(f"There is no computer called {computer[:40]} here any more. Close this and look again.")
    name = " ".join("".join(c if c.isprintable() else " " for c in name).split())[:40].strip()
    if name:
        db.ex("INSERT INTO hw_names(device,name) VALUES(?,?) ON CONFLICT(device) DO UPDATE SET name=excluded.name",
              _name_key(full), name)
    else:
        db.ex("DELETE FROM hw_names WHERE device=?", _name_key(full))
    return name


def called(label: str, name: str) -> str:
    """A device for the model: its own label, and the user's name for it if there is one."""
    return f'{label}, which the user calls "{name}"' if name else label


# ---------------------------------------------------------------- per-project device permissions

def allowed(pid: int) -> list[dict]:
    return _named(db.q("SELECT device AS id, label, kind FROM hw_allowed WHERE project_id=? ORDER BY kind, device", pid))


def set_allowed(pid: int, devices: list[dict]):
    db.ex("DELETE FROM hw_allowed WHERE project_id=?", pid)
    for d in devices[:64]:
        did = str(d["id"])[:200]
        try:
            did = "/".join(split_id(did))
        except HwError:
            pass  # kept as given; it shows as not connected until a bridge of that name exists
        db.ex("INSERT OR IGNORE INTO hw_allowed(project_id,device,label,kind) VALUES(?,?,?,?)",
              pid, did, str(d.get("label", ""))[:200], str(d.get("kind", ""))[:20])


def auto_approve(pid: int) -> bool:
    r = db.one("SELECT hw_auto_approve FROM projects WHERE id=?", pid)
    return bool(r and r["hw_auto_approve"])


def set_auto_approve(pid: int, on: bool):
    db.ex("UPDATE projects SET hw_auto_approve=? WHERE id=?", 1 if on else 0, pid)


def _check(pid: int, device: str, op: str, want_risk: set) -> tuple[str, str, str, str]:
    """-> (risk, full device id, bridge name, device id on that bridge)."""
    if op not in OPS:
        raise HwError(f"unknown op '{op}'. Ops: " + ", ".join(f"{k} ({v[0]})" for k, v in OPS.items()))
    risk, kind, _ = OPS[op]
    if risk not in want_risk:
        other = "hw_write" if risk != "read" else "hw_read"
        raise HwError(f"{op} is a {risk} operation: use {other}")
    ok = {x["id"] for x in allowed(pid)}
    b = d = None
    try:
        b, d = split_id(device)
        full = f"{b}/{d}"
    except HwError:
        full = device
    if full not in ok:
        raise HwError(f"device '{device}' is not allowed for this project. Allowed: {', '.join(sorted(ok)) or 'none'}"
                      " (the user ticks devices in the project's Hardware card; call hw_devices)")
    if b is None:
        b, d = split_id(device)  # raises the "which bridge?" error
    return risk, full, b, d


# ---------------------------------------------------------------- approvals

def _live(run_id, **kw):
    import agent  # late import: agent imports tools imports this module
    agent.live(run_id, **kw)


def _cancelled(run_id) -> bool:
    import agent
    return run_id in agent.CANCEL


def ask_approval(run_id: int, pid: int, op: str, device: str, label: str, params: dict, risk: str,
                 reason: str, file_info: str = "") -> None:
    """Block until the user approves (returns) or denies / lets it expire / cancels the run (HwError)."""
    if op == "serial_send":  # one approval may cover the whole run for console work on the same port
        prior = db.one("SELECT id FROM approvals WHERE run_id=? AND op=? AND device=? AND status='approved' "
                       "AND scope='run'", run_id, op, device)
        if prior:
            return
    lines = [f"{'WRITE' if risk == 'write' else 'CAUTION'}: {OPS[op][2]}",
             f"Device: {label or device}  ({device})"]
    shown = {k: v for k, v in params.items() if k != "data"}
    if shown:
        lines.append("Settings: " + ", ".join(f"{k}={v}" for k, v in shown.items()))
    if "data" in params:
        lines.append(f"Text to send: {json.dumps(params['data'])[:300]}")
    if file_info:
        lines.append(file_info)
    lines.append(f"Model's reason: {reason.strip()[:400] or '(none given)'}")
    if op in ("spi_flash_write", "swd_program"):
        lines.append("The bridge reads and saves the current contents first, and verifies after writing.")
    summary = "\n".join(lines)
    if auto_approve(pid):  # the project's on/off switch: run it now, but still show and log it
        aid = db.ex("INSERT INTO approvals(run_id,project_id,op,device,params,risk,summary,status,scope,created,decided) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)", run_id, pid, op, device, json.dumps(params), risk, summary,
                    "approved", "auto", time.time(), time.time())
        db.add_step(run_id, "approval", summary, tool=op, args=params,
                    meta={"approval_id": aid, "risk": risk, "device": device, "auto": True})
        return
    wait_approval(run_id, pid, op, device, label, params, risk, summary, op == "serial_send")


def wait_approval(run_id: int, pid: int, op: str, device: str, label: str, params: dict, risk: str, summary: str,
                  run_scope_ok: bool = False) -> None:
    """Show the question in the run and wait for the answer. Also used for MCP tools (risk "mcp")."""
    aid = db.ex("INSERT INTO approvals(run_id,project_id,op,device,params,risk,summary,status,scope,created) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)", run_id, pid, op, device, json.dumps(params), risk, summary,
                "pending", "once", time.time())
    db.add_step(run_id, "approval", summary, tool=op, args=params,
                meta={"approval_id": aid, "risk": risk, "device": device, "run_scope_ok": run_scope_ok})
    _live(run_id, phase="waiting for your approval", detail=f"{op} on {label or device}")
    what = f"the use of {label}" if risk == "vm" else f"{op} on {label or device}"
    deadline = time.time() + APPROVAL_TIMEOUT
    while True:
        a = db.one("SELECT status, scope FROM approvals WHERE id=?", aid)
        if a["status"] != "pending":
            break
        if _cancelled(run_id) or time.time() > deadline:
            db.ex("UPDATE approvals SET status='expired', decided=? WHERE id=? AND status='pending'", time.time(), aid)
            a = {"status": "expired"}
            break
        time.sleep(0.5)
    _live(run_id, phase="running tool", detail=f"{op} on {label or device}")
    if a["status"] == "approved":
        db.add_step(run_id, "status", f"You approved {what}"
                    + (" for the rest of this run." if a.get("scope") == "run" else "."))
        return
    db.add_step(run_id, "status", f"{what[0].upper() + what[1:] if risk == 'vm' else what} was {'denied' if a['status'] == 'denied' else 'not approved in time'}.")
    raise HwError(f"the user {'DENIED' if a['status'] == 'denied' else 'did not approve'} {op} on {device}. Do not "
                  "retry it; continue with other work or explain in your answer what you would need.")


def decide(aid: int, decision: str, scope: str = "once") -> dict:
    a = db.one("SELECT * FROM approvals WHERE id=?", aid)
    if not a:
        raise HwError("no such approval")
    if a["status"] != "pending":
        return a
    st = "approved" if decision == "approve" else "denied"
    sc = "run" if scope == "run" and (a["op"] == "serial_send" or a["risk"] == "mcp") and st == "approved" else "once"
    db.ex("UPDATE approvals SET status=?, scope=?, decided=? WHERE id=? AND status='pending'", st, sc, time.time(), aid)
    return db.one("SELECT * FROM approvals WHERE id=?", aid)


# ---------------------------------------------------------------- jobs + results

def _audit(pid, run_id, op, device, params, job, status, detail):
    db.ex("INSERT INTO hw_audit(project_id,run_id,op,device,params,job,status,detail,created) VALUES(?,?,?,?,?,?,?,?,?)",
          pid, run_id, op, device, json.dumps({k: v for k, v in params.items()})[:1000], job, status,
          (detail or "")[:1000], time.time())


def _preview(p: Path) -> str:
    n = p.name
    b = p.read_bytes()[:200_000] if p.stat().st_size < 50 << 20 else b""
    if n == "smart.json":
        return _smart_summary(b)
    if n.endswith((".txt", ".json")) or n.startswith(("serial", "transcript")):
        t = ANSI.sub(b"", b).decode("utf-8", "replace")     # a console's colours; the file keeps them
        if n.endswith(".bin"):
            t = "".join(c if c.isprintable() or c in "\n\t" else ("" if c == "\r" else ".") for c in t)
        return t[:1500] + ("\n[...]" if len(t) > 1500 else "")
    return ""


def _smart_summary(b: bytes) -> str:
    try:
        d = json.loads(b)
    except ValueError:
        return b.decode("utf-8", "replace")[:1500]
    L = [f"model: {d.get('model_name')}  serial: {d.get('serial_number')}  firmware: {d.get('firmware_version')}",
         f"capacity: {d.get('user_capacity', {}).get('bytes')} bytes  protocol: {d.get('device', {}).get('protocol')}",
         f"SMART overall: {'PASSED' if d.get('smart_status', {}).get('passed') else 'FAILED or unknown'}",
         f"power-on hours: {d.get('power_on_time', {}).get('hours')}  temperature: {d.get('temperature', {}).get('current')} C"]
    watch = {5: "Reallocated_Sector_Ct", 10: "Spin_Retry_Count", 184: "End-to-End_Error", 187: "Reported_Uncorrect",
             188: "Command_Timeout", 196: "Reallocated_Event_Count", 197: "Current_Pending_Sector",
             198: "Offline_Uncorrectable", 199: "UDMA_CRC_Error_Count"}
    for a in d.get("ata_smart_attributes", {}).get("table", []):
        if a.get("id") in watch:
            raw = a.get("raw", {}).get("value")
            flag = "  <-- nonzero" if raw and a["id"] != 188 else ""
            L.append(f"  {a['id']:>3} {a.get('name')}: raw {raw} (normalized {a.get('value')}, threshold "
                     f"{a.get('thresh')}){flag}")
    nv = d.get("nvme_smart_health_information_log")
    if nv:
        L.append(f"  NVMe: percentage_used {nv.get('percentage_used')}%, media_errors {nv.get('media_errors')}, "
                 f"critical_warning {nv.get('critical_warning')}, unsafe_shutdowns {nv.get('unsafe_shutdowns')}, "
                 f"available_spare {nv.get('available_spare')}%")
    errs = d.get("ata_smart_error_log", {}).get("extended", {}).get("count") or \
        d.get("ata_smart_error_log", {}).get("summary", {}).get("count")
    if errs:
        L.append(f"  ATA error log entries: {errs}")
    st = d.get("ata_smart_self_test_log", {}).get("standard", {}).get("table", [])[:3]
    for t in st:
        L.append(f"  self-test: {t.get('type', {}).get('string')} -> {t.get('status', {}).get('string')}")
    return "\n".join(L)


def collect(pid: int, bname: str, st: dict) -> str:
    """Download a finished job's files into hardware/<op>-<job>/ and describe them."""
    dest = db.project_dir(pid) / "hardware" / f"{st['op']}-{st['id']}"
    dest.mkdir(parents=True, exist_ok=True)
    total = sum(f["size"] for f in st["files"])
    free = shutil.disk_usage(db.DATA).free
    if total > free - (5 << 30):
        return (f"job {bname}/{st['id']} finished but its files ({total / 1e9:.1f} GB) do not fit on the RE Bench "
                f"server ({free / 1e9:.1f} GB free); they stay on bridge '{bname}' in "
                f"/var/lib/rebench-bridge/jobs/{st['id']}")
    out, prev = [], []
    with _client(bname, timeout=600) as c:
        for f in st["files"]:
            p = dest / Path(f["name"]).name
            if not (p.exists() and p.stat().st_size == f["size"]):
                h = hashlib.sha256()
                with c.stream("GET", f"/jobs/{st['id']}/files/{f['name']}") as r, open(p, "wb") as fh:
                    if r.status_code != 200:
                        raise HwError(f"could not download {f['name']} (HTTP {r.status_code})")
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
                        h.update(chunk)
                if h.hexdigest() != f["sha256"]:
                    p.unlink(missing_ok=True)
                    raise HwError(f"{f['name']} arrived corrupted (sha256 mismatch); call hw_job "
                                  f"(job='{bname}/{st['id']}') again")
            rel = p.relative_to(db.project_dir(pid)).as_posix()
            out.append(f"{rel}  ({f['size']} bytes, sha256 {f['sha256'][:16]}...)")
            if p.suffix.lower() == ".png" and f["size"] < 4 << 20:
                out.append(f"[image: {rel}]")
            pv = _preview(p)
            if pv:
                prev.append(f"--- {rel} ---\n{pv}")
    tips = {"image": "Analyse it with the disk tool (layout, ls, recover...).",
            "spi_flash_read": "Analyse it like firmware: binwalk_scan, entropy, extract, strings.",
            "logic_capture": "Decode it with the sigrok tool.",
            "swd_dump": "Decompile it with processor + base_address = the dump address.",
            "host_info": "acpidump.txt can be decompiled with extract (method acpi)."}
    return ("saved to the project:\n" + "\n".join(out) + ("\n" + tips[st["op"]] if st["op"] in tips else "")
            + ("\n\n" + "\n\n".join(prev) if prev else ""))


def _wait(pid, run_id, bname, st, wait_s) -> str:
    end = time.time() + wait_s
    dev = f"{bname}/{st['device']}"
    while st["status"] == "running" and time.time() < end:
        if _cancelled(run_id):
            try:
                bridge(bname, "POST", f"/jobs/{st['id']}/cancel")
            except HwError:
                pass
            raise HwError("run cancelled; the bridge job was stopped")
        _live(run_id, phase="running tool",
              detail=f"{st['op']} on {dev}: {st.get('message') or 'working'}"
                     + (f" ({st['progress']}%)" if st.get("progress") is not None else ""))
        time.sleep(2)
        st = bridge(bname, "GET", f"/jobs/{st['id']}")
    if st["status"] == "running":
        return (f"job {bname}/{st['id']} is still running ({st.get('progress') or '?'}%: {st.get('message')}). "
                f"Call hw_job(job='{bname}/{st['id']}') later to collect the result, or cancel=true to stop it.")
    _audit(pid, run_id, st["op"], dev, st.get("params") or {}, f"{bname}/{st['id']}", st["status"], st.get("message"))
    if st["status"] != "done":
        raise HwError(f"{st['op']} {st['status']}: {st.get('message')}")
    return f"{st['op']} on {dev}: {st.get('message')}\n" + collect(pid, bname, st)


def _params(args: dict) -> dict:
    return {k: args[k] for k in PARAM_KEYS if args.get(k) not in (None, "")}


# ---------------------------------------------------------------- typing into a console

ANSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|\x1b[=>78cM]")
LINE_KEYS = b"\t\r\n\x03\x04\x15\x1a\x1c"     # Tab, Enter, Ctrl+C, D, U, Z and \: keys somebody uses while typing commands
ONLY_ECHO: dict[str, tuple[int, float]] = {}    # device -> how many lines in a row came back as nothing but themselves, and since when


def _keys(data: str) -> bytes:
    """What the bridge types for it: \\r, \\x03 and so on are the keys they stand for."""
    try:
        return data.encode("utf-8").decode("unicode_escape").encode("latin-1")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return data.encode("utf-8")


def with_enter(data: str, enter: bool | None = None) -> str:
    """The text with Enter behind it, unless it has one. The model can't be relied on for that: it may mean the line break at the end as Enter,
    and Ollama takes the last line break off every value. Then all commands stand behind each other on one line and none of them runs.
    Not after a key like Ctrl+C, not after raw bytes or arrow keys, and not with enter=False."""
    raw = _keys(data)
    if enter is False or not raw or raw.endswith((b"\r", b"\n")):
        return data
    if not enter:
        try:
            odd = any(ord(c) < 32 and ord(c) not in LINE_KEYS or ord(c) == 127 for c in raw.decode("utf-8"))
        except UnicodeDecodeError:
            odd = True
        if odd or raw[-1] < 32 or not raw.strip(b" "):
            return data
    return data + ("\n" if b"\n" in raw and b"\r" not in raw else "\r")


def _console(pid: int, device: str, st: dict, text: str) -> str:
    """Says so when a console gave back nothing but what was typed. Otherwise it looks like an answer, and the model waits and types on."""
    p = db.project_dir(pid) / "hardware" / f"{st['op']}-{st['id']}" / "transcript.bin"
    if not p.is_file():
        return text
    sent, _, got = p.read_bytes().partition(b"\n--- received ---\n")
    sent = sent.partition(b"--- sent ---\n")[2]
    plain = lambda b: re.sub(rb"\^[@-_?]|[\x00-\x20\x7f]", b"", ANSI.sub(b"", b))
    if not plain(sent).startswith(plain(got)):      # something else came back
        ONLY_ECHO.pop(device, None)
        return text
    if not got:
        note = "NOTHING CAME BACK, not even the typed text. The console is off or not connected, or baud rate or wiring are wrong."
    elif b"\x03" in sent and not plain(sent):
        note = ("CTRL+C BROUGHT NO PROMPT BACK. What is running there ignores it, or the console hangs. If nothing else helps either, say so in your "
                "answer: the user can restart the device.")
    elif not sent.endswith((b"\r", b"\n")):
        note = "ONLY THE TYPED TEXT CAME BACK. It was typed without Enter: it stands on the command line and has not run."
    else:
        n, since = ONLY_ECHO.get(device, (0, time.time()))
        ONLY_ECHO[device] = (n + 1, since)
        note = ("ONLY THE TYPED TEXT CAME BACK, no output and no prompt. So this command, or one before it, is still running or hangs." if not n else
                f"AGAIN ONLY THE TYPED TEXT CAME BACK, {n + 1} times in a row now. Nothing typed in the last {max(1, round((time.time() - since) / 60))} min has run.")
        note += (" What is typed now waits in line, and all of it runs later. To wait until it is done, listen with serial_capture. \\x03 (Ctrl+C) ends "
                 "what is running and throws away what waits in line.")
    first, _, rest = text.partition("\n")
    return f"{first}\n{note}\n{rest}"


# ---------------------------------------------------------------- the model's tools

def t_hw_devices(pid, run_id, **_):
    al = allowed(pid)
    if not al:
        return "No hardware is enabled for this project (the user ticks devices in the project's Hardware card)."
    st = status_all()
    live = {d["id"]: d for b in st for d in b.get("devices", [])}
    L = []
    for b in st:
        if b.get("error"):
            L.append(f"Bridge {b['name']}: {b['error']}")
        else:
            h = b["health"]
            L.append(f"Bridge {b['name']}: machine {h['host']}"
                     f"{' (TEST MODE: emulated devices)' if h.get('test_mode') else ''}"
                     f"{'' if h.get('allow_writes') else ' (read-only)'}")
    L.append("Devices you may use (pass the full id, <bridge>/<device>):")
    for d in al:
        x = live.get(d["id"])
        if not x:
            L.append(f"- {d['id']}: NOT CONNECTED right now ({called(d['label'], d['name'])})")
            continue
        L.append(f"- {d['id']}: {called(x['label'], x['name'])}" + (f"  [protected: {x.get('why_protected')}]" if x.get("protected") else ""))
        for op in x["ops"]:
            r = OPS.get(op, ("?", "", ""))
            L.append(f"    {op} ({'hw_read' if r[0] == 'read' else 'hw_write, asks the user'}): {r[2]}")
    L.append("Results are saved under hardware/ in the project; analyse them with the normal tools.")
    return "\n".join(L)


def t_hw_read(pid, run_id, device, op, **args):
    try:
        _, full, b, d = _check(pid, device, op, {"read"})
        params = _params(args)
        st = bridge(b, "POST", "/jobs", {"op": op, "device": d, "params": params})
        _audit(pid, run_id, op, full, params, f"{b}/{st['id']}", "started", "")
        return _wait(pid, run_id, b, st, WAIT_READ)
    except HwError as e:
        raise _tool_error(e)


def t_hw_write(pid, run_id, device, op, reason="", file="", enter=None, **args):
    try:
        risk, full, b, d = _check(pid, device, op, {"caution", "write"})
        params = _params(args)
        if op == "serial_send" and params.get("data"):
            params["data"] = with_enter(params["data"], enter)      # before the question, so what you approve is what is typed
        data, finfo = None, ""
        if op in ("spi_flash_write", "swd_program", "apk_install"):
            if not file:
                raise HwError(f"{op} needs file=<project path of the image to write>")
            base = db.project_dir(pid).resolve()
            p = (base / file).resolve()
            if base not in p.parents or not p.is_file():
                raise HwError(f"no such project file: {file}")
            if p.stat().st_size > MAX_WRITE_FILE:
                raise HwError("image larger than 64 MB")
            data = p.read_bytes()
            finfo = f"File to write: {file} ({len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()[:16]}...)"
        label = next((x["label"] for x in allowed(pid) if x["id"] == full), full)
        ask_approval(run_id, pid, op, full, label, params, risk, reason, finfo)
        body = {"op": op, "device": d, "params": params, "approved": True}
        if data is not None:
            body["data_b64"] = base64.b64encode(data).decode()
        st = bridge(b, "POST", "/jobs", body, timeout=120)
        _audit(pid, run_id, op, full, params, f"{b}/{st['id']}", "started (approved)", reason[:300])
        out = _wait(pid, run_id, b, st, WAIT_READ)
        return _console(pid, full, st, out) if op == "serial_send" else out
    except HwError as e:
        raise _tool_error(e)


def t_hw_job(pid, run_id, job, cancel=False, **_):
    try:
        b, j = split_id(job)
        st = bridge(b, "GET", f"/jobs/{j}")
        if f"{b}/{st['device']}" not in {x["id"] for x in allowed(pid)}:
            raise HwError("that job belongs to a device this project may not use")
        if cancel:
            bridge(b, "POST", f"/jobs/{j}/cancel")
            return f"asked bridge '{b}' to stop job {j}"
        return _wait(pid, run_id, b, st, WAIT_READ)
    except HwError as e:
        raise _tool_error(e)


def _tool_error(e):
    import tools
    return tools.ToolError(str(e))


SCHEMA_PARAMS = {
    "baud": {"type": "integer"}, "seconds_each": {"type": "integer"},
    "seconds": {"type": "integer", "description": "how long to record. serial_send: the longest wait for the answer (default 5)"},
    "samplerate": {"type": "string", "description": "e.g. 1m, 24m"}, "samples": {"type": "integer"},
    "channels": {"type": "string", "description": "e.g. D0,D1"},
    "trigger": {"type": "string", "description": "e.g. D0=f"},
    "address": {"type": "string", "description": "hex, e.g. 0x50 (I2C) or 0x08000000 (memory)"},
    "length": {"type": "string", "description": "bytes, hex or decimal"},
    "chip": {"type": "string", "description": "flashrom chip name, only if the read asks for it"},
    "target": {"type": "string", "description": "OpenOCD target, e.g. stm32f1x, nrf52, rp2040"},
    "retries": {"type": "integer", "description": "image: retry passes over bad areas (default 1)"},
}
DEVICE_PARAM = {"type": "string", "description": "full device id from hw_devices: <bridge>/<device>, "
                "e.g. laptop/serial:ttyUSB0"}
