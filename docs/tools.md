# The tools

A job starts with the tools that fit its files and loads others when it needs them (`tool_catalog`, `load_tools`).

| Area | Tools |
|---|---|
| Orient | `list_files`, `file_info` (type, processor, protections, libraries, packers), `read_file`, `pdf_text`, `metadata` (ExifTool) |
| Bytes | `strings` (ASCII and UTF-16), `hexdump`, `search` (text, hex or regex across all files), `entropy` (finds packed or encrypted regions), `find_crypto` (constants of AES, SHA, MD5, CRC32, TEA, Blowfish, ChaCha, DES, Base64, PEM/DER), `floss` (strings a program decodes while it runs) |
| Code | `decompile` (Ghidra 12.2, kept per file; finds `main` in stripped programs, decompiles any address on demand, shows the bytes of the globals each function uses and the texts in Go programs, recognizes raw firmware of ARM Cortex-M chips), `read_symbol`, `r2` (radare2, reading and analysis only), `diff`, `yara`, `xrefs` (who uses what, call trees), `annotate` (keeps the names it worked out), `capa` (what a program does), `decompile_managed` (Java, Android, .NET, Python), `goresym`, `demangle` |
| Firmware | `binwalk_scan`, `extract` (7z, SquashFS, UBI, JFFS2, UPX, APK, device trees, uImage, `unblob`, `vmlinux-to-elf`), `svd` (names a chip's registers, their fields and what those do), `disk` (disk images, deleted files) |
| Recordings | `pcap` (tshark), `sigrok` (UART, I2C, SPI, CAN and 100 more; finds an unknown baud rate) |
| Compute and run | `python` (with capstone, unicorn, pycryptodome, pyelftools, lief, z3 and `gcc`), `run` (Linux programs, also for ARM, MIPS, PowerPC and RISC-V under QEMU, whole systems in QEMU, Windows programs under Wine, .NET, Java, WebAssembly), `gdb` (also for the other processors) |
| Write and build | `write_file`, `edit_file`, `manage_file`; for apps also `app_test`, `browser_test`, `app_gui`, `deps_fetch` |
| Hardware | `hw_devices`, `hw_read`, `hw_write`, `hw_job` ([the bridge](hardware-bridge.md)) |
| Virtual machine | `vm_run`, `vm_copy`, `vm_screen`, `vm_reset` ([virtual machines](virtual-machines.md)) |
| Web | `web_search`, `web_read`, when the project allows it |
| Report and memory | `record_finding`, `get_output`, `recall`, `remember` ([memory](memory.md)) |

[Offline analysis](offline-analysis.md) has examples for ARM64 cross-compiling, Linux kernels, whole systems in QEMU, memory
dumps and looking up known security holes.

**Setup** explains every tool in plain words, and **Check all** runs each of them once for real.

## Add your own

**Setup, Add a tool**: a Python package, an Ubuntu program or a file you upload. No rebuild and no restart. They are kept in
the data volume (`app/addons.py`) and run only in the sandbox, without network. Python packages need a ready-made wheel.

## MCP servers

**Setup, Connect one**: a server with a web address. You tick the tools the model may use, each project opts in, and tools
that aren't marked read-only ask you first. Addresses and tokens stay in a volume the sandbox can't see (`app/mcp_client.py`).
Servers that are started with a command don't work yet.
