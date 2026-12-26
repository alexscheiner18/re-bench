# The uncensored model

`qwen4-uncensored:35b-q4` is Qwen 4 35B with its refusals taken out. It was made by
[AtomicChat](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF) and has the same open license as the original
(Apache 2.0). It is 39 GB big, needs about as much memory as the normal one, and you pick it per project under **Options**.

**Do you need it?** Often not: the normal Qwen 4 didn't refuse any task of [the benchmark](../bench/README.md). The uncensored one
solved all four building tasks it was given, two of them more slowly:

| Task | Normal | Uncensored |
|---|---|---|
| `binscan` | 6 minutes | 7 minutes |
| `crc32go` | 6 minutes | 7 minutes |
| `framepage` | 8 minutes | 39 minutes |
| `todoapi` | 11 minutes | 18 minutes |

That was one run each.
It has not been measured on taking things apart. It says yes to more, so judging what is right stays with you. The rule for RE Bench
is the same as always: only take apart what is yours, or what you have permission for.

## Getting it

It isn't in Ollama's own library, and a plain `ollama pull` from Hugging Face usually leaves out what it needs to use tools. These
are the steps it was made with here. You need the normal `qwen4:35b-a3b-q4_K_M` installed (the part that looks at pictures comes from
there), Docker, and about 80 GB of free disk for a while.

1. Download it (39 GB) and check that it arrived in one piece:

   ```bash
   mkdir -p ~/models/qwen4-uncensored && cd ~/models/qwen4-uncensored
   B=https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/v6
   N=Qwen4-35B-A3B-Uncensored
   for f in $N-AD-Q4_K_M-00001-of-00002.gguf $N-AD-Q4_K_M-00002-of-00002.gguf $N-Repair-LoRA.gguf; do
     curl -fL -C - --retry 5 -O "$B/$f"
   done
   sha256sum -c <<'EOT'
   0348b2cef11d8364a3c24da4ff85bcedda56e1d2bf32a8c6920f3045b107eb82  Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00001-of-00002.gguf
   4efe6316660dd33f098820555c7f94b5c4d8c895421185b228314be08c8fd651  Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00002-of-00002.gguf
   3b7dcd443e382f838a2e39a8a20d499bee2adf2f1095d1e99e263975618fb1ae  Qwen4-35B-A3B-Uncensored-Repair-LoRA.gguf
   EOT
   ```

   Only go on if it says OK three times.

2. Join the two halves:

   ```bash
   L="docker run --rm -u $(id -u):$(id -g) -v $PWD:/m"; I=ghcr.io/ggml-org/llama.cpp:full
   $L --entrypoint /app/llama-gguf-split $I --merge /m/$N-AD-Q4_K_M-00001-of-00002.gguf /m/joined.gguf && rm $N-AD-Q4_K_M-0000?-of-00002.gguf
   ```

3. Work in the small correction its makers publish beside it. Ollama can't do that by itself for this model, so `host/merge_lora.py` does:

   ```bash
   cp ~/rebench/host/merge_lora.py . && $L --entrypoint python3 $I /m/merge_lora.py /m/joined.gguf /m/$N-Repair-LoRA.gguf /m/repaired.gguf && rm joined.gguf
   ```

4. Tell Ollama about it, with the same settings as the normal Qwen 4:

   ```bash
   cat > Modelfile <<EOT
   FROM ./repaired.gguf
   FROM $(ollama show --modelfile qwen4:35b-a3b-q4_K_M | grep ^FROM | sed -n 2p | cut -d' ' -f2)
   TEMPLATE {{ .Prompt }}
   RENDERER qwen4
   PARSER qwen4
   PARAMETER temperature 1
   PARAMETER top_k 20
   PARAMETER top_p 0.95
   PARAMETER min_p 0
   PARAMETER repeat_penalty 1
   PARAMETER presence_penalty 0
   PARAMETER draft_num_predict 4
   EOT
   ollama create qwen4-uncensored:35b-q4 -f Modelfile && rm repaired.gguf
   ```

   The two lines `RENDERER` and `PARSER` are what lets it use tools.

After that it is in the list of models. The commands of one step belong together, and all steps run in the same terminal, because
the later ones use the names set in the first two.
