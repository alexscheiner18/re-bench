# RE Bench results

## qwen3.5:35b-a3b-q4_K_M  (5/6 passed)
context 64K, GPU layers auto · `20261216-0558-qwen3.5_35b-a3b-q4_K_M.json, 20261216-1259-qwen3.5_35b-a3b-q4_K_M.json, 20261216-1924-qwen3.5_35b-a3b-q4_K_M.json`

| case | result | time | tool calls | errors | verified by running | avg tok/s | missing |
|---|---|---|---|---|---|---|---|
| license | PASS (done) | 12m50s | 27 | 3 | yes | 25.9 | - |
| implant | PASS (done) | 29m41s | 53 | 3 | yes | 22.5 | - |
| firmware | PASS (done) | 14m28s | 22 | 1 | yes | 25.8 | - |
| uart | PASS (done) | 1m34s | 5 | 0 | no | 26.3 | - |
| dns | PASS (done) | 4m02s | 10 | 0 | no | 26.9 | - |
| vm | FAIL (failed) | 50m07s | 41 | 5 | yes | 22.0 | N3sted-VM_4ever! |

Errors:
- vm: model stopped without an answer or a tool call

## qwen3.8:27b-q4_K_M  (5/5 passed)
context 32K, GPU layers 38 · `20261216-0840-qwen3.8_27b-q4_K_M.json, 20261216-1638-qwen3.8_27b-q4_K_M.json, 20261216-1707-qwen3.8_27b-q4_K_M.json`

| case | result | time | tool calls | errors | verified by running | avg tok/s | missing |
|---|---|---|---|---|---|---|---|
| license | PASS (done) | 30m38s | 17 | 2 | yes | 4.1 | - |
| implant | PASS (done) | 75m15s | 18 | 3 | yes | 3.7 | - |
| firmware | PASS (done) | 24m54s | 23 | 0 | yes | 3.9 | - |
| uart | PASS (done) | 3m26s | 2 | 0 | no | 4.1 | - |
| dns | PASS (done) | 9m25s | 7 | 0 | no | 3.9 | - |

## qwen4:35b-a3b-q4_K_M  (24/24 passed)
context 128K, GPU layers auto · `20261216-1733-qwen4_35b-a3b-q4_K_M.json, 20261216-2213-qwen4_35b-a3b-q4_K_M.json, 20261217-0137-qwen4_35b-a3b-q4_K_M.json, 20261217-0218-qwen4_35b-a3b-q4_K_M.json, 20261219-0302-qwen4_35b-a3b-q4_K_M.json, 20261219-0420-qwen4_35b-a3b-q4_K_M.json, 20261219-0651-qwen4_35b-a3b-q4_K_M.json, 20261219-1414-qwen4_35b-a3b-q4_K_M.json, 20261219-1451-qwen4_35b-a3b-q4_K_M.json, 20261226-1459-qwen4_35b-a3b-q4_K_M.json, 20261226-1502-qwen4_35b-a3b-q4_K_M.json, 20261226-1505-qwen4_35b-a3b-q4_K_M.json, 20261226-1511-qwen4_35b-a3b-q4_K_M.json`

| case | result | time | tool calls | errors | verified by running | avg tok/s | missing |
|---|---|---|---|---|---|---|---|
| license | PASS (done) | 4m47s | 11 | 0 | yes | 28.6 | - |
| implant | PASS (done) | 7m10s | 14 | 0 | yes | 18.7 | - |
| firmware | PASS (done) | 6m16s | 16 | 0 | yes | 18.9 | - |
| uart | PASS (done) | 2m45s | 7 | 1 | no | 28.6 | - |
| dns | PASS (done) | 2m50s | 6 | 0 | no | 29.0 | - |
| vm | PASS (done) | 12m53s | 18 | 0 | yes | 19.9 | - |
| apk | PASS (done) | 26m41s | 62 | 6 | yes | 18.9 | - |
| dotnet | PASS (done) | 10m47s | 34 | 1 | yes | 19.3 | - |
| uarttool | PASS (done) | 28m58s | 53 | 2 | no | 18.6 | - |
| goagent | PASS (done) | 7m32s | 14 | 2 | yes | 21.0 | - |
| armdebug | PASS (done) | 54m35s | 89 | 1 | yes | 17.5 | - |
| pyinst | PASS (done) | 5m49s | 13 | 0 | no | 14.5 | - |
| electron | PASS (done) | 2m16s | 12 | 2 | yes | 20.9 | - |
| wasm | PASS (done) | 9m35s | 15 | 1 | yes | 19.9 | - |
| peres | PASS (done) | 21m58s | 58 | 2 | yes | 16.2 | - |
| stm32 | PASS (done) | 39m28s | 20 | 1 | no | 24.0 | - |
| usbimg | PASS (done) | 1m41s | 9 | 0 | no | 21.4 | - |
| hwrouter | PASS (done) | 3m17s | 10 | 0 | no | 19.8 | - |
| binscan | PASS (done) | 5m36s | 8 | 0 | yes | 20.6 | - |
| crc32go | PASS (done) | 6m21s | 18 | 0 | yes | 21.1 | - |
| framepage | PASS (done) | 7m36s | 14 | 2 | yes | 21.0 | - |
| tempgtk | PASS (done) | 3m55s | 10 | 0 | yes | 20.6 | - |
| tallyrebuild | PASS (done) | 23m32s | 122 | 0 | yes | 19.6 | - |
| todoapi | PASS (done) | 11m19s | 11 | 0 | yes | 22.1 | - |

## qwen4-uncensored:35b-q4  (4/4 passed)
context 128K, GPU layers auto · `20261219-0515-qwen4-uncensored_35b-q4.json, 20261219-1510-qwen4-uncensored_35b-q4.json`

| case | result | time | tool calls | errors | verified by running | avg tok/s | missing |
|---|---|---|---|---|---|---|---|
| binscan | PASS (done) | 6m55s | 19 | 0 | yes | 18.8 | - |
| crc32go | PASS (done) | 6m42s | 20 | 2 | yes | 18.2 | - |
| framepage | PASS (done) | 38m58s | 102 | 16 | yes | 18.8 | - |
| todoapi | PASS (done) | 18m12s | 20 | 0 | yes | 18.8 | - |

## Side by side

| case | qwen3.5:35b-a3b-q4_K_M | qwen3.8:27b-q4_K_M | qwen4:35b-a3b-q4_K_M | qwen4-uncensored:35b-q4 |
|---|---|---|---|---|
| license | ✅ 12m | ✅ 30m | ✅ 4m | - |
| implant | ✅ 29m | ✅ 75m | ✅ 7m | - |
| firmware | ✅ 14m | ✅ 24m | ✅ 6m | - |
| uart | ✅ 1m | ✅ 3m | ✅ 2m | - |
| dns | ✅ 4m | ✅ 9m | ✅ 2m | - |
| vm | ❌ 50m | - | ✅ 12m | - |
| apk | - | - | ✅ 26m | - |
| dotnet | - | - | ✅ 10m | - |
| uarttool | - | - | ✅ 28m | - |
| goagent | - | - | ✅ 7m | - |
| armdebug | - | - | ✅ 54m | - |
| pyinst | - | - | ✅ 5m | - |
| electron | - | - | ✅ 2m | - |
| wasm | - | - | ✅ 9m | - |
| peres | - | - | ✅ 21m | - |
| stm32 | - | - | ✅ 39m | - |
| usbimg | - | - | ✅ 1m | - |
| hwrouter | - | - | ✅ 3m | - |
| binscan | - | - | ✅ 5m | ✅ 6m |
| crc32go | - | - | ✅ 6m | ✅ 6m |
| framepage | - | - | ✅ 7m | ✅ 38m |
| tempgtk | - | - | ✅ 3m | - |
| tallyrebuild | - | - | ✅ 23m | - |
| todoapi | - | - | ✅ 11m | ✅ 18m |
