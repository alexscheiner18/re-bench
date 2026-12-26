# Living together with the rest of the server

A 36 GB model on a server that also does other things can bring everything else to a halt. This is what RE Bench does about
it, and what you can add.

## What it does by itself

1. **It checks before it loads.** If loading a model would leave less than `RESERVE_GB` of RAM for everything else, it doesn't
   start and says so, instead of pushing the server into swapping.
2. **One job at a time.** The others wait in a queue.
3. **Its own parts are limited** (`docker-compose.yml`): the app to 1 GB of RAM and 2 processor cores, the sandbox to 5 GB and
   4 cores, both at low priority and without special rights.
4. **It watches itself** (`app/selfcheck.py`). Every 20 seconds it looks at its own RAM, the limits for Ollama, the server's
   RAM and the disk. What stays wrong for 40 seconds shows up on every page and under **Setup, The server**, and goes to
   Discord once if you connected it, together with what helps. A full swap alone doesn't count: idle programs are parked there. For
   this the app may read two folders of the server (see `docker-compose.yml`) and change nothing in them.

## Limits for Ollama

`host/50-rebench.conf` limits Ollama itself. **Its numbers are for a server with 48 GB of RAM and 16 threads, so change
`MemoryHigh`, `MemoryMax` and `CPUQuota` first.** Then put it in place:

```bash
./host/setup-host.sh          # asks for the sudo password; Ollama keeps running
./host/setup-host.sh --check  # only looks whether the file, systemd and the kernel agree
```

With the numbers as they are, Ollama gets:

- 30 GB of RAM, with a hard stop at 32 GB. Most of what it holds is a copy of the model file, which Linux can drop at any
  time, so a limit below the size of the model still works. It cost 3% of the speed here;
- 12 of 16 threads, at the lowest priority, and low priority on the disk;
- the first place in line if memory ever runs out and the kernel has to end something, so that it isn't one of your services;
- one loaded model at a time.

To change a limit, edit the file and run the script again. Don't use `systemctl set-property` for it: that writes files of
its own, they lose against this one the next time systemd reads its files, and every system update makes it do that. Here a
limit had silently fallen back that way and nobody noticed for five days. That is why there is a check now.

## Messages to your phone

**Setup, Alerts** sends a Discord message through a webhook of a private channel when a job is done or has failed, when the
model waits for your OK, or when the server has a problem. Only the project's name and what happened are sent. The link is
kept in a volume the sandbox can't see (`app/notify.py`).

## Backups and moving

Everything you made is in the Docker volume `rebench_rebench-data`: a SQLite database and one folder per project. Settings
with secrets (the Discord link, tokens of bridges and MCP servers) are in `rebench_rebench-secrets` and in the database, so
treat a backup like a password.

`docker compose down` stops everything and keeps your projects. With `-v` it deletes them too.

## If something doesn't work

- **"Model server is down"** (in the bar at the top): Ollama isn't running, it only listens on `127.0.0.1`, or the firewall keeps containers out. See step 1 of the
  [installation](../README.md#install). If the address range in the firewall rule doesn't fit your Docker,
  `docker network inspect rebench_default` shows the right one.
- **The page doesn't open from another computer:** `REBENCH_ADDRESS` in `.env` is empty or isn't an address of this server.
  After changing it: `docker compose up -d`.
- **"This model isn’t installed yet":** the page shows the command that gets it.
- **"RE Bench doesn't know the address ...":** you open it under a domain of your own, for example through a reverse proxy. Write
  that name after `REBENCH_HOSTS=` in `.env`, then `docker compose up -d`.
- **"There wasn’t enough free memory to load the model":** pick a smaller model or a smaller context under Options, or turn something else off.
