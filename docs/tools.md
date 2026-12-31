# All the tools

The model can use 54 tools. Behind them stand about 90 programs and libraries, all of them free. RE Bench brings nearly all of them
along, so you don't have to install them one by one. A job starts with the tools that fit its files and loads others when it needs them.

- [What the model can use](#what-the-model-can-use)
- [The programs behind it](#the-programs-behind-it)
- [Python libraries](#python-libraries-for-its-own-scripts)
- [Chips it knows](#chips-it-knows)
- [Real devices](#real-devices)
- [Add your own](#add-your-own)
- [MCP servers](#mcp-servers)

**Setup** in RE Bench explains every tool too, and **Check all** there runs each of them once for real.

## What the model can use

### Files and text: open, search and compare

| Tool | What it does | Runs |
|---|---|---|
| `list_files` | Lists every file in the project | RE Bench |
| `file_info` | Says what a file is and how it's protected | file, rabin2, Detect It Easy, pefile, UPX |
| `read_file` | Opens a text file | RE Bench |
| `pdf_text` | Turns a PDF into text | Poppler (pdftotext) |
| `strings` | Pulls readable text out of any file | Python |
| `hexdump` | Shows the raw bytes | Python |
| `search` | Finds text or bytes across all files | Python |
| `metadata` | Reads photo, PDF and Office details | ExifTool |
| `diff` | Compares two files | radiff2, Python's difflib |

### Programs: take code apart

| Tool | What it does | Runs |
|---|---|---|
| `r2` | Looks around inside a program | radare2 |
| `decompile` | Turns machine code into readable C | Ghidra |
| `decompile_managed` | The same for Android, Java, .NET and Python | jadx (Java, Android), ILSpy (.NET), pycdc (Python), jsbeautifier, WABT (WebAssembly) |
| `read_symbol` | Reads one named value out of a program | radare2 |
| `gdb` | Runs a program step by step | GDB, with QEMU for ARM, MIPS, PowerPC and RISC-V |
| `xrefs` | Shows what uses what | Ghidra |
| `annotate` | Saves the names it has worked out | Ghidra |
| `capa` | Lists what a program can do | capa |
| `floss` | Recovers hidden text | FLOSS |
| `goresym` | Gets the names back in Go programs | GoReSym |
| `demangle` | Makes C++ and Rust names readable | c++filt |

### Firmware and disks: unpack and recover

| Tool | What it does | Runs |
|---|---|---|
| `binwalk_scan` | Finds files hidden inside firmware | binwalk |
| `extract` | Unpacks archives, firmware and apps | 7-Zip, unsquashfs, ubi_reader, jefferson, Apktool, UPX, dtc, dumpimage, binwalk, pyinstxtractor-ng, pefile, UEFIExtract, iasl, unblob, vmlinux-to-elf |
| `entropy` | Shows which parts are packed or encrypted | Python |
| `find_crypto` | Spots known encryption tables | Python, with tables of known constants |
| `disk` | Searches disk images, deleted files too | The Sleuth Kit, foremost, PhotoRec, libewf |
| `svd` | Names a chip's registers | CMSIS-SVD, register maps of 38 chips |
| `yara` | Checks files against rules | YARA |

### Signals and network: read recordings

| Tool | What it does | Runs |
|---|---|---|
| `pcap` | Reads network captures | tshark (Wireshark) |
| `sigrok` | Decodes logic analyzer recordings | sigrok-cli, with more than 100 decoders |

### Hardware: use what’s plugged in

| Tool | What it does | Runs |
|---|---|---|
| `hw_devices` | Lists what's plugged in | the bridge |
| `hw_read` | Reads from a device | the bridge: ddrescue, smartctl, pySerial, sigrok-cli, flashrom, i2c-tools, adb |
| `hw_write` | Changes a device, after your OK | the bridge: pySerial, flashrom, OpenOCD, i2c-tools, adb |
| `hw_job` | Follows long copies | the bridge |

### Virtual machine: try things in a complete computer

| Tool | What it does | Runs |
|---|---|---|
| `vm_run` | Runs commands in it, after your OK | libvirt and the machine's guest agent |
| `vm_copy` | Copies files in and out | libvirt and the machine's guest agent |
| `vm_screen` | Looks at its screen, clicks and types | libvirt |
| `vm_reset` | Puts it back to its start, only in projects where it's put back by itself | libvirt |

### Building and running: write code and test it

| Tool | What it does | Runs |
|---|---|---|
| `python` | Runs Python scripts it writes | Python with the libraries below, GCC, also for ARM64, Volatility 3, cve-bin-tool |
| `run` | Runs a program, sealed off | Linux directly, QEMU (ARM, MIPS, PowerPC, RISC-V, and whole systems), Wine (Windows, not on ARM64 computers), .NET, Java, Node.js (WebAssembly), strace |
| `write_file` | Makes a file for you | RE Bench |
| `edit_file` | Changes part of a file | RE Bench |
| `manage_file` | Deletes, renames and copies files | RE Bench |
| `deps_fetch` | Gets libraries for an app | PyPI, npm and the Go module server |
| `app_test` | Runs an app's tests | pytest, Go, Node.js |
| `app_gui` | Tries a desktop app on a screen | GTK 4 on a virtual screen (Xvfb, xdotool, scrot) |
| `browser_test` | Tries a web page, at phone size too | Chromium (Playwright) |

### Web: look things up

| Tool | What it does | Runs |
|---|---|---|
| `web_search` | Searches the web | SearXNG, its own search engine |
| `web_read` | Reads a page or PDF | httpx, Poppler for PDFs |

### Notes and memory: keep track of the work

| Tool | What it does | Runs |
|---|---|---|
| `record_finding` | Adds a finding to your report | RE Bench |
| `recall` | Searches earlier work | SQLite full-text search |
| `remember` | Keeps a note for next time | RE Bench |
| `get_output` | Reads more of a long result | RE Bench |
| `tool_catalog` | Lists the tools it could load | RE Bench |
| `load_tools` | Loads more tools | RE Bench |

## The programs behind it

Versions as they are in the image of December 2026. For the ones without a number it is the version your system brings along.

### Taking programs apart

| Program | Version | What for |
|---|---|---|
| [Ghidra](https://ghidra-sre.org) | 12.2 | Turns machine code into readable C. Made by the NSA |
| [radare2](https://www.radare.org) | 6.0.7 | Disassembler; also rabin2 and radiff2 |
| [GDB](https://www.sourceware.org/gdb/) | 17.1 | Debugger, for foreign processors too |
| [Detect It Easy](https://github.com/horsicq/Detect-It-Easy) | 4.0.0 | Recognizes compilers, packers and protection |
| [capa](https://github.com/mandiant/capa) | 10.0.0 | Says what a program can do |
| [FLOSS](https://github.com/mandiant/flare-floss) | 3.2.0 | Finds texts a program only puts together while it runs |
| [GoReSym](https://github.com/mandiant/GoReSym) | 3.4.1 | Names and versions in Go programs |
| [YARA](https://virustotal.github.io/yara/) | 4.5.5 | Searches files by rules |
| [GNU Binutils](https://www.gnu.org/software/binutils/) | 2.46 | c++filt, objdump and the like, for all processors |
| [UPX](https://upx.github.io) | 4.2.4 | Unpacks packed programs |
| [strace](https://strace.io) | 6.19 | Shows what a running program asks the system for |

### Android, Java, .NET, Python, JavaScript, WebAssembly

| Program | Version | What for |
|---|---|---|
| [jadx](https://github.com/skylot/jadx) | 1.5.7 | Android and Java back to source code |
| [Apktool](https://apktool.org) | 2.7.0 | Unpacks Android apps with their resources |
| [ILSpy](https://github.com/icsharpcode/ILSpy) | 11.3 | .NET back to source code |
| [pycdc](https://github.com/zrax/pycdc) | b428976 | Python bytecode back to source code |
| [pyinstxtractor-ng](https://github.com/pyinstxtractor/pyinstxtractor-ng) | 2026.7.3 | Takes PyInstaller programs apart |
| [xdis](https://github.com/rocky/python-xdis) | 6.3.0 | Reads the bytecode of many Python versions |
| [jsbeautifier](https://github.com/beautifier/js-beautify) | 2.0.3 | Makes squeezed JavaScript readable |
| [WABT](https://github.com/WebAssembly/wabt) | 1.0.36 | Reads WebAssembly |

### Firmware

| Program | Version | What for |
|---|---|---|
| [binwalk](https://github.com/ReFirmLabs/binwalk) | 2.4.3 | Finds and unpacks what is inside an image |
| [unblob](https://unblob.org) | 26.11.26 | A second opinion, with many more formats |
| [vmlinux-to-elf](https://github.com/marin-m/vmlinux-to-elf) | 1.4.0 | Makes a Linux kernel readable for the other tools |
| [ubi_reader](https://github.com/onekey-sec/ubi_reader) | 0.8.16 | UBI and UBIFS flash |
| [jefferson](https://github.com/onekey-sec/jefferson) | 0.4.8 | JFFS2 flash |
| [squashfs-tools](https://github.com/plougher/squashfs-tools) | 4.7.5 | SquashFS |
| mtd-utils | 2.3.0 | Flash file systems |
| [U-Boot tools](https://www.u-boot.org) | 2025.10 | Boot images (dumpimage) |
| [dtc](https://git.kernel.org/pub/scm/utils/dtc/dtc.git) | 1.7.2 | Device trees |
| [UEFIExtract](https://github.com/LongSoft/UEFITool) | A78 | PC firmware (BIOS, UEFI) |
| [ACPICA (iasl)](https://www.acpica.org) | 20251212 | ACPI tables of a PC |
| [CMSIS-SVD](https://github.com/cmsis-svd/cmsis-svd-data) | 38 chips | Names and meanings of chip registers |

### Archives, disks and recovery

| Program | Version | What for |
|---|---|---|
| [7-Zip](https://www.7-zip.org) | 26.00 | Nearly every archive |
| unar, cpio, lz4, zstd, xz, lzop, lziprecover |  | The other formats |
| [The Sleuth Kit](https://www.sleuthkit.org) | 4.12.1 | Partitions and files on disk images, deleted ones too |
| [PhotoRec (TestDisk)](https://www.cgsecurity.org) | 7.2 | Recovers files without a file system |
| [foremost](https://foremost.sourceforge.net) | 1.5.7 | Cuts files out of raw data |
| [libewf](https://github.com/libyal/libewf) | 20140816 | Forensic images (E01) |
| [ExifTool](https://exiftool.org) | 13.50 | Hidden details in photos, PDFs and documents |
| [Poppler](https://poppler.freedesktop.org) | 26.01 | Texts from PDFs |
| mtools, dosfstools, e2fsprogs, sparse image tools |  | FAT, ext4 and Android images |

### Recordings

| Program | Version | What for |
|---|---|---|
| [tshark](https://www.wireshark.org) | 4.6.4 | Network recordings, from Wireshark |
| [sigrok-cli](https://sigrok.org) | 0.7.2 | Logic-analyzer recordings: UART, I2C, SPI, CAN, JTAG, SWD and many more |

### Memory dumps and known security holes

| Program | Version | What for |
|---|---|---|
| [Volatility 3](https://github.com/volatilityfoundation/volatility3) | 2.28.2 | Takes memory dumps apart |
| [cve-bin-tool](https://github.com/intel/cve-bin-tool) | 3.4 | Compares a parts list with known security holes |

### Running and building

| Program | Version | What for |
|---|---|---|
| [QEMU](https://www.qemu.org) | 10.2.1 | Runs programs and whole systems for ARM, MIPS, PowerPC, RISC-V and x86 |
| [Wine](https://www.winehq.org) | 10.0 | Runs Windows programs |
| [.NET](https://dotnet.microsoft.com) | 10 | Runs .NET programs |
| [OpenJDK](https://openjdk.org) | 25 | Runs Java, Ghidra and jadx |
| [Node.js](https://nodejs.org) | 22 | JavaScript and WebAssembly |
| [Python](https://www.python.org) | 3.14 | Scripts and apps |
| [GCC](https://gcc.gnu.org) | 15.2 | C and C++, for ARM64 too |
| [Go](https://go.dev) | 1.26 | Command-line tools and servers in one file |
| [GTK](https://www.gtk.org) | 4.22 | Linux programs with windows |
| [pytest](https://pytest.org) | 9.2 | Tests |
| [Playwright with Chromium](https://playwright.dev) | 1.66 | Tries web pages, at phone size too |
| Xvfb, xdotool, scrot |  | A virtual screen with mouse, keyboard and pictures |

### On the computer with the devices (the bridge)

| Program | Version | What for |
|---|---|---|
| [ddrescue](https://www.gnu.org/software/ddrescue/) |  | Copies failing drives |
| [smartmontools](https://www.smartmontools.org) |  | Health of drives |
| [pySerial](https://github.com/pyserial/pyserial) |  | Serial consoles |
| [flashrom](https://www.flashrom.org) |  | Flash chips |
| [OpenOCD](https://openocd.org) |  | Chips over SWD and JTAG |
| i2c-tools |  | Chips on an I2C bus |
| [sigrok-cli](https://sigrok.org) |  | Logic analyzers |
| [adb](https://developer.android.com/tools/adb) |  | Android phones |
| dmidecode, acpidump, lm-sensors, pciutils, usbutils |  | What the computer itself is made of |

### Around it

| Program | Version | What for |
|---|---|---|
| [Ollama](https://ollama.com) |  | Runs the model |
| [SearXNG](https://github.com/searxng/searxng) |  | The search engine for "Use the web" |
| [libvirt](https://libvirt.org) |  | The virtual machines |
| [FastAPI and SQLite](https://fastapi.tiangolo.com) |  | RE Bench itself |
| [MCP](https://modelcontextprotocol.io) | 2.4 | The connection to MCP servers |

## Python libraries for its own scripts

| Library | Version | What for |
|---|---|---|
| capstone | 5.0.9 | Disassembles for many processors |
| unicorn | 2.1.4 | Runs pieces of machine code step by step |
| LIEF | 1.0.0 | Reads and changes Linux, Windows and Mac programs |
| pyelftools | 0.33 | Reads Linux programs |
| pefile | 2024.8 | Reads Windows programs |
| pycryptodome | 4.8.0 | Encryption: AES, RC4, RSA and more |
| z3 | 5.5 | Solves equations and conditions |
| NumPy | 2.5.5 | Calculates with large tables of numbers |
| SciPy | 1.18.1 | Filters and analyzes signals |
| Pillow | 13.0.0 | Reads and changes pictures |
| Scapy | 2.8.0 | Reads network packets |
| cantools | 46.0.0 | Messages on a car's CAN bus |

## Chips it knows

`svd` turns an address like `0x40021000` into the register's name, its fields and what they mean, for 38 chips: STM32 F0, F1, F2, F3, F4, F7, G0, H7, L0 and L4 (17 maps), nRF51, nRF52, nRF52840, nRF5340, nRF9160, RP2040, ESP32, ESP32-C3, ESP32-S3, ESP8266, SAM D21, SAM3X8E, SAM E51, GD32VF103, LPC176x, i.MX RT1062, Kinetis K20 and KL25Z, MSP432, Tiva TM4C123, FE310.

## Real devices

Over [the bridge](hardware-bridge.md) there are 17 operations. Reading works right away, everything else asks you first.

| | Operations |
|---|---|
| Reads | drive health, image of a drive, what the computer is made of, serial console (finds the speed, records), logic analyzer, I2C registers, flash chip, Android phone (what it is, picture of its screen) |
| Asks first | looking for I2C chips, stopping a chip and reading its registers or memory over SWD/JTAG, typing into a serial console, writing a flash chip, programming a chip, installing an app on an Android phone |

## Add your own

**Setup, Add a tool**: a Python package, an Ubuntu program or a file you upload. No rebuild and no restart. They are kept in
the data volume (`app/addons.py`) and run only in the sandbox, without network. Python packages need a ready-made wheel.

## MCP servers

**Setup, Connect one**: a server with a web address. You tick the tools the model may use, each project opts in, and tools
that aren't marked read-only ask you first. Addresses and tokens stay in a volume the sandbox can't see (`app/mcp_client.py`).
Servers that are started with a command don't work yet.

[Offline analysis](offline-analysis.md) has examples for ARM64 cross-compiling, Linux kernels, whole systems in QEMU, memory
dumps and looking up known security holes.
