# Hardware bridge

Lets RE Bench's model work with real hardware (drives, serial consoles, flash chips, debug probes) plugged into
**another computer**, for example a spare laptop on your desk, never into the server RE Bench runs on. Several
bridges can be connected at once, and you plug an adapter into whichever is closest.

Each bridge has a short name in RE Bench (Hardware page). Devices are named `<bridge>/<device>`, e.g.
`laptop/serial:ttyUSB0` or `desk/spi:ch341a_spi`, so a project ticks exactly which machine's adapter the
model may use. A bridge that's switched off just shows as offline; the others keep working.

## Giving devices a name

A device comes with the name its maker gave it. For a phone or board that runs Linux that is something like
`Linux 6.12.0 with fe980000.usb CDC Composite Gadget`. On the **Hardware** page, **Give it a name** lets you call
it what you want. You then see that name on Home, in projects and in the questions that need your OK. The model gets
it too, next to the device's id, so you can write "use the Linux phone".

A name belongs to one device on one computer. It stays when you unplug the device, rename the computer, or start a
new kernel on a device that runs Linux. A project's tick is stricter: it is for the exact device. The kernel's
version is part of the id of a device that runs Linux, so after a new version, tick it again in the project.
Check: `bench/test_hardware.py`.

## How it stays safe

- **No shell.** The bridge (`bridge/rebench_bridge.py`) accepts only 17 named operations, each with checked
  settings. Anything else is refused.
- **You choose the devices.** Tick them when you start something on Home, or later in the project's Hardware tab. The
  model can only use devices you tick there.
- **Reads are automatic; anything else asks you.** Operations that change a device (serial_send, flash write,
  microcontroller programming) or may disturb it (I2C scan, halting a CPU over SWD) show a "Needs your OK" card in
  the project and on Home. The run waits up to 30 minutes; no answer counts as "no". A denied action is not retried.
  Typing into a serial console can be approved for the rest of one run.
- **"Change hardware without asking" switch, per project, off by default.** When on, those operations run as
  soon as the model asks (you confirm once when turning it on). Each one is still shown in
  the run as "It didn't have to ask" and logged. Turning it off applies from the model's next request, even
  mid-run. Backups, read-only drive imaging and the protected-disk rule apply either way.
- **Drives can't be written.** To image a drive, the root helper gives the bridge user a temporary *read-only*
  permission on that one disk. Disks with anything mounted (or used by swap, LVM or RAID), and the bridge
  machine's own system disk, can't be imaged; SMART health checks still work on them.
- **Backups before writes.** Before writing a flash chip, the bridge reads it until two reads match and saves
  that as backup_before_write.bin. The image must match the chip size, and flashrom must report VERIFIED after
  writing. Before programming a microcontroller, the bridge saves the current contents first.
- **Audit log.** The bridge appends every request to `/var/lib/rebench-bridge/audit.jsonl`, which the model
  can't reach. RE Bench keeps its own log and every approval decision (Hardware page, "What it has done").
- **Token + private network.** The bridge requires a random token, and it's best reached over your home network or a VPN such
  as Tailscale.

## Operations

| Op | Risk | Device | Tool on the bridge |
|---|---|---|---|
| smart | read | drive | smartctl (SATA/NVMe health) |
| image | read | drive | ddrescue (fast pass, then retries; map of unreadable areas) |
| host_info | read | the bridge machine | dmidecode, acpidump, lspci, lsusb, sensors |
| serial_autobaud / serial_capture | read | USB-serial adapter | pyserial |
| logic_capture | read | logic analyzer | sigrok-cli (.sr, decoded in RE Bench) |
| i2c_dump | read | I2C bus | i2cdump |
| spi_flash_read | read | CH341A / FT2232 / Pi SPI | flashrom (read until two reads match) |
| i2c_scan, swd_regs, swd_dump | caution | I2C / debug probe | i2cdetect, OpenOCD |
| serial_send, spi_flash_write, swd_program | write | | pyserial, flashrom, OpenOCD |
| android_info, android_screenshot | read | Android phone with USB debugging on | adb |
| apk_install | write | Android phone with USB debugging on | adb |

Results land in the project under `hardware/` and the normal tools analyse them (disk, binwalk, sigrok,
decompile...).

## Typing on a console

- **Enter is pressed for the model.** It types a command, RE Bench adds Enter, and the question you approve shows both. Keys
  like Ctrl+C, raw bytes and arrow keys go out as they are, and the model can ask for text without Enter.
- **The answer ends when the prompt is back,** not after the whole time the model allowed. A command that works for a long time
  without a word is waited for. When several lines are typed at once, all of them have to be answered.
- **Only the typed text came back?** Then the step says so, and the model reads what it means: something is still running there, and
  what is typed waits in line. From the second time on it waits 20 seconds at most.

Ending the wait early needs version 1.2 of the bridge. An older one works too, but always waits the whole time; click the computer on the
Hardware page to see whether it is older.

Checks: `bench/test_bridge.py` (a real shell behind a pretend cable) and `bench/test_hardware.py`.

## Setting up a Linux computer (a laptop, a Raspberry Pi 5)

1. Copy the `bridge` folder from the repo to it, e.g. `scp -r bridge you@laptop:`.
2. On it: `cd bridge && sudo sh install.sh`. This installs the tools and a `rebench-bridge` system user, the
   root helper plus a sudoers rule that allows only that helper, udev rules for USB programmers, and a systemd
   service. It prints an address and a token.
3. In RE Bench, open **Hardware**, then **Add a computer with hardware**. Enter a name (`laptop`), the address and the
   token, then press Add it.
4. Plug in an adapter, press **Look again**, then **Use in a new project** (or tick it in a project's Hardware tab).

A Pi Zero 2 W is too small (512 MB of RAM, one USB port, too slow for imaging drives).

## Setting up a Windows PC

**This has not been tried on a real Windows PC yet.** The scripts were only checked for syntax errors, so take a Linux
computer if you can.

The bridge is Linux software, so on Windows 10/11 it runs inside WSL2, in its own small Debian called
`rebench-bridge`. The files in your other WSL distros aren't touched.

1. Copy the `bridge` folder to the PC.
2. Open PowerShell **as administrator** and run:
   `powershell -ExecutionPolicy Bypass -File <path>\bridge\windows\setup.ps1 -ServerAddress <address of your server>`
   It:
   - says what it is going to do and asks. WSL has to restart, which ends everything that runs in it, Docker Desktop
     too. It shows what is running, so you can save your work first;
   - installs WSL if needed (then asks for one restart and a re-run) and the `rebench-bridge` Debian, with
     systemd on;
   - switches WSL to **mirrored networking** in `%USERPROFILE%\.wslconfig`, after asking you. This applies to
     all your WSL distros and Docker Desktop's WSL backend, and the old file is kept as
     `.wslconfig.before-rebench`;
   - runs the normal `install.sh` inside it;
   - adds a Hyper-V firewall rule letting port 8765 in only from Tailscale (100.64.0.0/10) and the server
     (`-ServerAddress`);
   - adds a logon task that keeps the bridge running without a window;
   - installs usbipd-win;
   - prints the address (the PC's Tailscale address, else its LAN address) and the token.
3. Add it on RE Bench's Hardware page with a name such as `desk`.
4. **USB adapters have to be handed to WSL.** After plugging one in, run `bridge\windows\rebench-usb.ps1` as
   administrator. It lists the USB devices; pick the adapter's BUSID. While an adapter is attached, Windows
   itself can't use it.
   - `-BusId 2-3 -Keep` re-attaches that adapter every time it's plugged in.
   - `-Detach` gives it back to Windows.

Limits on Windows:
- **Drive imaging is awkward.** A whole drive can only reach WSL with `wsl --mount \\.\PHYSICALDRIVEn --bare`
  (as administrator, with the drive offline in Windows). For drives, use a Linux computer.
- **Image space.** Images and dumps are stored inside WSL's virtual disk, which grows on C:.
- **Mirrored networking needs Windows 11 22H2 or newer.**

To update a bridge later, copy the new `bridge` folder over and run the installer again (`install.sh` or
`setup.ps1`). It keeps the token.

## Tested so far

Tested with emulated devices (a bridge in TEST MODE; the Hardware page says so):
- serial console: autobaud, capture, send with approval
- flashrom emulated W25Q128 chip: read, wrong-size write refused, write with backup and verify, readback
- sigrok demo analyzer
- imaging from a disk-image file
- denied approvals, a device not ticked for the project, path tricks on downloads, no token
- several bridges: the old single-bridge setting moves over automatically, renaming a bridge keeps the
  projects' ticks, and a bridge that's switched off shows as offline while the others keep working

Qwen 4 passed the `hwrouter` benchmark: it identified the board from the console, read the serial number with
one approved `printenv`, and found the Wi-Fi password in the flash dump.

With a real bridge (a laptop with a Debian-family Linux, set up with `install.sh`) it has worked with the USB serial
console of a phone that runs Linux.

**Not yet tested on real hardware:** SWD/JTAG (OpenOCD), I2C, flash programmers, and real drives (the read-only
permission, SMART). Check these the first time you plug something in.

## Adapters worth having (cheap, all supported)

- **USB-UART adapter, 3.3 V** (CP2102 or FT232RL; one with a 1.8 V option helps with newer boards): serial
  consoles.
- **CH341A programmer + SOIC-8 test clip** (get the 1.8 V adapter too): reading SPI flash on routers, BIOS
  chips, and IoT boards.
- **USB logic analyzer** (24 MHz 8-channel "Saleae-compatible" fx2lafw): decoding UART, SPI and I2C.
- **ST-Link V2** (or a Raspberry Pi Pico flashed as debugprobe): SWD on STM32 and other Cortex-M chips.
- **USB 3 to SATA/NVMe dock or adapter**: imaging and checking drives.
