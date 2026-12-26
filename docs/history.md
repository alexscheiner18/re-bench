# What was built, and what it taught us

RE Bench was made in nine days in December 2026, one job at a time: use it, see where the model gets stuck, look for the
reason, fix that. This is the short version. The measurements are from one server (48 GB of RAM, 12 GB of graphics memory in
two older cards, 16 threads) and one model (Qwen 4 35B), so take them as hints, not as laws.

## In order

- **December 15 to 17, taking things apart.** Projects with files, questions, findings and a report. Tools in a container
  without network. Ghidra, radare2, gdb, then the special cases: Go, .NET, Android, packed Python, Electron, WebAssembly,
  Windows programs under Wine, firmware, chip register maps, disk images. A benchmark with known answers from day one.
- **December 17 and 18, real devices.** The bridge: a small program on another computer that gives the model serial consoles,
  flash chips and drives. Reading is free, every change asks first.
- **December 18, memory and web.** Notes from job to job, a search over earlier work, a search engine of its own.
- **December 18 to 22, building apps.** Web pages, command-line tools, servers, Linux programs. Rebuilding a program from a
  description alone. Versions, your own code as a start.
- **December 18 to 22, the pages.** Plain words instead of logs, the same on PC and phone, alerts.
- **December 21, more tools and more protection.** Add your own tools, MCP servers, offline tools for firmware and whole
  systems, a lockdown per project.
- **December 22, virtual machines.** The model works in a real desktop: looks at the screen, clicks, types, installs.
- **December 23, thinking better.** Everything in the next section. Then self-checks, and **Plan it**.

## What helped the model most

None of this is prompt magic. Each time the model seemed to be "too weak", something around it was in the way.

- **Give it back its own thoughts.** They were thrown away after every step, as is common. With them it began its next step
  with a thought 59 of 60 times, without them 47 of 60. It costs little space.
- **Never change what it has already read.** Taking older pictures out of the conversation to save space made the model server
  read everything after them again. A look at the screen took 35 to 62 seconds that way, and 7 when they stay.
- **Say what a result means.** A register map that only shows `0x4` makes the model guess. One that says "divided by 2" doesn't.
  A click that changed nothing has to say so, or it is repeated for minutes. A test that hangs has to say that it hung.
- **Let it test its own work.** Ten ordinary programming tasks: 4 right on the first try without running anything, 9 as projects
  where it could run and test. Its plan was right every time, small slips broke it.
- **Files where it expects them.** 46 of 730 Python calls had failed only because a file was in another folder. Now every
  program starts in a folder that has them all.
- **Tell it what is fast.** With measured numbers in the tool's description (a loop in C is about 1,000 times as fast as in
  Python, trying RC4 keys 47 times) it began to use the compiler for long searches.
- **Remembered answers have to be worked out again.** Otherwise one wrong note misleads every later job.
- **Let it guess one word ahead, not four.** Qwen 4 guesses its next words and checks each guess, so this only changes the speed.
  With most of the model on the processor (tokens a second, thinking / writing code):

  | Words ahead | 4 (its makers' setting) | 3 | 2 | 1 | none |
  |---|---|---|---|---|---|
  | Speed | 21 / 24 | 24 / 28 | 30 / 32 | **33 / 33** | 27 / 27 |

  Over 73,000 recorded steps the first guess was right 76% of the time, the second 41%, the third 13%.

## What made no difference

- Coaching sentences such as "suspect your own search first": 3 of 5 with it, 3 of 5 without.
- More memory for Ollama: 18.5 instead of 18.0 tokens a second with 40 GB instead of 32.
- Other numbers of threads. Reading in larger portions even ran out of graphics memory.
- 256K of context instead of 128K: all six tries solved the same task.

## Still weak

- **Exact code in one go.** Without a test run it makes small slips. In RE Bench that costs time, not the result, as long as the
  thing can be tested.
- **Its reports can be too rosy.** A finished job had really reached its goal, but the report left out that the program had
  come to a standstill afterwards. Look at the result yourself.
- **Not tried yet:** virtual machines with UEFI, debug probes (SWD/JTAG) and real drives over the bridge, the bridge on
  Windows, Android apps.
