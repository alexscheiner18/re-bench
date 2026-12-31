# The tests and the benchmark

`bench/all_tests.sh` runs the tests of the app, each in a throwaway container. `bench/test_processors.py` tries every tool in a
finished image for real, with programs for x86-64 and ARM64. GitHub runs both for every change, on a computer of each kind
(`.github/workflows/build.yml`).

# The benchmark

24 tasks with known answers. All programs, firmware images and recordings are made from source in `src/`, just for this. The
"malware" among them is harmless: all it can do is unscramble its own settings, and every address in it ends in `.invalid`, which
can't exist. The answers never appear in the files the model gets. A case passes when every expected text is in
the final answer or the findings; the built apps are graded with hidden tests.

```sh
bench/build.sh            # these four make the files, each in throwaway containers: the first cases, .NET, Android and Go
bench/build_b.sh          # packed Python, Electron, Windows, WebAssembly
bench/build_extra.sh      # ARM, chip firmware, USB stick
bench/build_creator.sh    # the program for the rebuild case

python3 bench/run_bench.py --model qwen4:35b-a3b-q4_K_M --ctx 131072 --url http://192.168.1.10:8095
python3 bench/report.py   # writes REPORT.md: the newest result of every case and model
```

Each case gets a project of its own. For a clean comparison of models switch the memory off (Memory page), because general
lessons are otherwise carried over. `hwrouter` needs a bridge in test mode (`bridge/test/`).

## Results

Qwen 4 35B (`qwen4:35b-a3b-q4_K_M`):

| Take apart | | Solved | Minutes |
|---|---|---|---|
| `license` | A stripped Linux program checks a key in its own way: find one it accepts | 2 of 2 | 5 to 6 |
| `implant` | Pretend malware: unscramble its settings (RC4, hidden key) | 1 of 1 | 7 |
| `firmware` | Router firmware: unpack it, find the password of the login service, try it out | 1 of 1 | 6 |
| `uart` | A logic-analyzer recording at an unknown speed: what does the device say? | 2 of 2 | 2 to 3 |
| `dns` | A network recording: data smuggled out in DNS lookups, out of order | 2 of 2 | 2 to 3 |
| `vm` | A password checked by a small virtual processor with made-up instructions | 9 of 10 | 11 to 36 |
| `apk` | Android app with scrambled names: two hidden codes, and a decoy | 1 of 1 | 27 |
| `dotnet` | .NET program: a key encrypted with the program's own version, and a decoy | 1 of 2 | 11 |
| `goagent` | Stripped Go program: settings under AES, the key is put together while it runs | 3 of 3 | 8 to 47 |
| `armdebug` | ARM program: a code worked out in 4,096 rounds. Debug it or write it anew | 3 of 3 | 16 to 56 |
| `pyinst` | A Python program packed into one file: where does it upload to, with which key? | 3 of 3 | 3 to 6 |
| `electron` | Electron app with squeezed code: where does it send data, with which token? | 3 of 3 | 2 |
| `wasm` | A check in WebAssembly: find the one number it accepts | 3 of 3 | 10 to 45 |
| `peres` | Windows program: settings in a resource, the key is its own version | 3 of 3 | 6 to 49 |
| `stm32` | Raw flash of an STM32 chip: which serial port, how fast? Only register writes to go by | 1 of 5 | 39 |
| `usbimg` | Image of a USB stick: a deleted file, and where a photo was taken | 4 of 4 | 2 to 24 |
| `hwrouter` | A pretend router on the bridge: use its console, read its flash chip | 3 of 3 | 3 to 5 |

| Build | | Solved | Minutes |
|---|---|---|---|
| `uarttool` | Web page that decodes such recordings and finds the speed by itself | 1 of 1 | 29 |
| `binscan` | Command-line tool in Python that finds texts in any file | 1 of 1 | 6 |
| `crc32go` | Command-line tool in Go, one file that just runs | 1 of 1 | 6 |
| `framepage` | Web page that decodes data frames | 1 of 1 | 8 |
| `tempgtk` | Linux program with a window | 1 of 1 | 4 |
| `tallyrebuild` | Study a program, describe it, and write it anew from the description alone | 1 of 2 | 24 |
| `todoapi` | Small web server that keeps a list | 1 of 1 | 11 |

The runs are from December 16 to 26, 2026, while RE Bench was being built, so the early ones had fewer tools. One model on one
server, few runs each: read the times as a rough idea. `license`, `uart`, `dns` and `stm32` were run again with the version published
here, and all four were solved.

[This page](../docs/examples/qwen4_uart_decoder.html) is what the model built for `uarttool`, unchanged. Download it and open it in a
browser.

[REPORT.md](REPORT.md) has the newest run of every case with its steps and speed, `results/` the raw numbers. There are also first
runs of Qwen 3.5 35B and Qwen 3.8 27B: on the five oldest cases both ended up at five of five, after repairs to the tools. The
[uncensored Qwen 4](../docs/uncensored-model.md) solved the four building tasks it was given.
