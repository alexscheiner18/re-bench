"""Bake a LoRA adapter into a GGUF: W' = W + (alpha/rank) * B @ A for each adapted tensor.
Every other tensor and all metadata are copied byte for byte. Usage: merge_lora.py BASE LORA OUT"""
import sys
sys.path.insert(0, "/app/gguf-py")
import numpy as np
import gguf
import gguf.quants as Q

base_p, lora_p, out_p = sys.argv[1:4]
base, lora = gguf.GGUFReader(base_p), gguf.GGUFReader(lora_p)
alpha = float(lora.fields["adapter.lora.alpha"].contents())
L = {t.name: t for t in lora.tensors}
targets = sorted({n.rsplit(".lora_", 1)[0] for n in L})
print("adapter targets:", targets, "alpha", alpha, flush=True)

new = {}
for name in targets:
    t = next(x for x in base.tensors if x.name == name)
    A = np.asarray(L[name + ".lora_a"].data, dtype=np.float32)   # (rank, n_in)
    B = np.asarray(L[name + ".lora_b"].data, dtype=np.float32)   # (n_out, rank)
    rank = A.shape[0]
    W = Q.dequantize(t.data, t.tensor_type).astype(np.float32).reshape(B.shape[0], A.shape[1])  # (n_out, n_in)
    assert W.shape == (B.shape[0], A.shape[1]), (W.shape, A.shape, B.shape)
    D = (alpha / rank) * (B @ A)
    print(f"{name}: {t.tensor_type.name} {W.shape}, |W| rms {np.sqrt((W**2).mean()):.5f}, "
          f"|delta| rms {np.sqrt((D**2).mean()):.6f}", flush=True)
    W += D
    qt = t.tensor_type
    try:
        data = Q.quantize(W, qt)
    except (NotImplementedError, Q.QuantError) as e:
        qt = gguf.GGMLQuantizationType.Q8_0
        print(f"  cannot re-quantize to {t.tensor_type.name} in python ({e}); using Q8_0", flush=True)
        data = Q.quantize(W, qt)
    err = np.sqrt(((Q.dequantize(data, qt) - W) ** 2).mean())
    print(f"  re-quantized to {qt.name}, rms error {err:.6f} (vs delta {np.sqrt((D**2).mean()):.6f})", flush=True)
    new[name] = (data, qt)
    del W, D

arch = base.fields["general.architecture"].contents()
w = gguf.GGUFWriter(out_p, arch=arch, endianess=base.endianess)
for f in base.fields.values():
    if f.name == gguf.Keys.General.ARCHITECTURE or f.name.startswith("GGUF."):
        continue
    vt = f.types[0]
    sub = f.types[-1] if vt == gguf.GGUFValueType.ARRAY else None
    w.add_key_value(f.name, f.contents(), vt, sub_type=sub)
for t in base.tensors:
    d, qt = new.get(t.name, (t.data, t.tensor_type))
    w.add_tensor_info(t.name, d.shape, d.dtype, d.nbytes, qt)
w.write_header_to_file()
w.write_kv_data_to_file()
w.write_ti_data_to_file()
for t in base.tensors:
    w.write_tensor_data(new[t.name][0] if t.name in new else t.data, tensor_endianess=base.endianess)
w.close()
print("MERGE-OK", out_p, flush=True)
