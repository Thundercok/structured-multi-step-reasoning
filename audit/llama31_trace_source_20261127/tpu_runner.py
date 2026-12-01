"""TPU v5e-8 (torch_xla SPMD, bfloat16) + CPU-testable static-shape runner for H5.

Implements docs/llama31_trace_source_prereg.md + docs/llama31_trace_source_prereg_amendment_20261127.md.
All parsing, strict filtering, intervention planning, outcome classification, and Holm-Bonferroni
statistical analyses are imported directly from `hf_runner.py` and `structured_llm` without modification.

Subcommands:
  smoke     [--model DIR]                         2-min synthetic check on TpuV5E8 (zero benchmark data)
  prep-pool --out BUNDLE_DIR
  gen-self  --bundle DIR --run DIR [--model DIR]
  train     --run DIR --seed S --src {self,human} [--model DIR]
  eval      --bundle DIR --run DIR --tag TAG --mode {base_prefill,tuned} [--adapter DIR] [--model DIR]
  analyze   --run DIR
"""
from __future__ import annotations

import argparse
from collections import Counter
import gc
import json
import platform
import random
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F

# Guard against broken system torchaudio C++ dylibs when importing text-only transformers models
sys.modules.setdefault("torchaudio", None)

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audit.llama31_trace_source_20261127.hf_runner import (
    BATCH_SIZE_EVAL,
    DEFAULT_MODEL,
    ITERS,
    LORA_ALPHA,
    LORA_RANK,
    LR,
    MAX_SEQ_LEN,
    NUM_LORA_LAYERS,
    TARGET_MODULES,
    _patch_peft_optional_backends,
    analyze_h5_run,
    cmd_prep_pool,
    format_training_chat,
    format_user_prompt,
    is_strict_trace_clean,
    keep_strict_record,
    read_jsonl,
    sha256_file,
    strip_stop_tokens,
    write_jsonl,
)
from structured_llm.counterfactual import plan_intervention
from structured_llm.evaluate import PREFILLS, summarize as summarize_eval
from structured_llm.intervene import classify
from structured_llm.trace import check

PROMPT_PAD_LEN = 1024
MAX_CACHE_LEN = 2048  # >= PROMPT_PAD_LEN + 1024 max_new_tokens

try:
    from transformers.cache_utils import Cache as _HFCacheBase
except Exception:
    _HFCacheBase = object


class FixedBufferCache(_HFCacheBase):
    """Version-proof static KV cache with explicit device-tensor write index for zero XLA recompilation."""

    def __init__(
        self,
        num_layers: int,
        batch_size: int,
        num_kv_heads: int,
        max_cache_len: int,
        head_dim: int,
        dtype: torch.dtype,
        device: torch.device,
        mesh=None,
        xs_mod=None,
    ) -> None:
        # Deliberately avoid super().__init__() differences across transformers 4.x / 5.x
        self.layers = []
        self.num_layers = num_layers
        self._max_cache_len = max_cache_len
        self.keys: list[torch.Tensor] = []
        self.values: list[torch.Tensor] = []
        for _ in range(num_layers):
            k = torch.zeros((batch_size, num_kv_heads, max_cache_len, head_dim), dtype=dtype, device=device)
            v = torch.zeros((batch_size, num_kv_heads, max_cache_len, head_dim), dtype=dtype, device=device)
            if mesh is not None and xs_mod is not None:
                xs_mod.mark_sharding(k, mesh, (None, "model", None, None))
                xs_mod.mark_sharding(v, mesh, (None, "model", None, None))
            self.keys.append(k)
            self.values.append(v)
        self.write_positions: torch.Tensor | None = None
        self._seen_tokens: int = 0

    def reset(self) -> None:
        for k, v in zip(self.keys, self.values):
            k.zero_()
            v.zero_()
        self._seen_tokens = 0
        self.write_positions = None

    def set_write_positions(self, pos: torch.Tensor, seen_after: int) -> None:
        self.write_positions = pos
        self._seen_tokens = seen_after

    def update(self, key_states: torch.Tensor, value_states: torch.Tensor, layer_idx: int, cache_kwargs=None):
        assert self.write_positions is not None, "Call set_write_positions before forward"
        self.keys[layer_idx].index_copy_(2, self.write_positions, key_states)
        self.values[layer_idx].index_copy_(2, self.write_positions, value_states)
        return self.keys[layer_idx], self.values[layer_idx]

    def get_seq_length(self, layer_idx: int = 0) -> int:
        return self._seen_tokens

    def get_max_cache_shape(self) -> int:
        return self._max_cache_len

    def get_max_length(self) -> int:
        return self._max_cache_len

    def get_mask_sizes(self, cache_position: torch.Tensor, layer_idx: int = 0) -> tuple[int, int]:
        return self._max_cache_len, 0


# ---------------------------------------------------------------------------
# XLA runtime initialization & 8-chip SPMD sharding
# ---------------------------------------------------------------------------
_XLA_STATE: dict | None = None


def init_accelerator(require_xla: bool = True) -> dict:
    global _XLA_STATE
    if _XLA_STATE is not None:
        return _XLA_STATE
    try:
        import numpy as np
        import torch_xla
        import torch_xla.core.xla_model as xm
        import torch_xla.distributed.spmd as xs
        import torch_xla.runtime as xr

        xr.use_spmd()
        n_dev = xr.global_runtime_device_count()
        dev = xm.xla_device()
        mesh = xs.Mesh(np.arange(n_dev), (n_dev,), ("model",)) if n_dev > 1 else None
        _XLA_STATE = {
            "is_xla": True, "dev": dev, "n_dev": n_dev,
            "xm": xm, "xs": xs, "xr": xr, "mesh": mesh,
            "dtype": torch.bfloat16,
        }
        print(f"[XLA] Initialized SPMD across {n_dev} TPU chips (device={dev})", flush=True)
        return _XLA_STATE
    except ImportError:
        if require_xla:
            raise
        _XLA_STATE = {
            "is_xla": False, "dev": torch.device("cpu"), "n_dev": 1,
            "xm": None, "xs": None, "xr": None, "mesh": None,
            "dtype": torch.float32,
        }
        return _XLA_STATE


def move_and_shard_llama(model: torch.nn.Module, accel: dict) -> torch.nn.Module:
    """Stream weights tensor-by-tensor onto XLA device and apply 1D Megatron-style SPMD sharding."""
    dev = accel["dev"]
    mesh = accel["mesh"]
    xs = accel["xs"]
    xm = accel["xm"]

    col_parallel = {"q_proj", "k_proj", "v_proj", "gate_proj", "up_proj", "embed_tokens", "lm_head"}
    row_parallel = {"o_proj", "down_proj"}

    for name, param in model.named_parameters():
        leaf = name.split(".")[-2] if "." in name else name
        # Handle PEFT base_layer naming: e.g. self_attn.q_proj.base_layer.weight
        if leaf == "base_layer" and len(name.split(".")) >= 3:
            leaf = name.split(".")[-3]

        param.data = param.data.to(dev)
        if mesh is not None and xs is not None and param.ndim == 2 and "lora_" not in name:
            if leaf in col_parallel and param.shape[0] % accel["n_dev"] == 0:
                xs.mark_sharding(param.data, mesh, ("model", None))
            elif leaf in row_parallel and param.shape[1] % accel["n_dev"] == 0:
                xs.mark_sharding(param.data, mesh, (None, "model"))

    for _, buf in model.named_buffers():
        buf.data = buf.data.to(dev)

    if xm is not None:
        xm.mark_step()
    return model


def build_4d_prefill_mask(
    real_lens: torch.Tensor, prompt_pad_len: int, max_cache_len: int, dtype: torch.dtype, dev: torch.device
) -> tuple[torch.Tensor, torch.Tensor]:
    """Return (mask_4d [B, 1, P, M], position_ids [B, P]) for left-padded prompts."""
    bsz = real_lens.shape[0]
    pad_start = prompt_pad_len - real_lens  # [B]
    p_idx = torch.arange(prompt_pad_len, device=dev)
    valid_prompt = p_idx.unsqueeze(0) >= pad_start.unsqueeze(1)  # [B, P]
    position_ids = (valid_prompt.long().cumsum(dim=-1) - 1).clamp(min=0)

    q_idx = p_idx.view(1, 1, prompt_pad_len, 1)
    k_idx = torch.arange(max_cache_len, device=dev).view(1, 1, 1, max_cache_len)
    ps_4d = pad_start.view(bsz, 1, 1, 1)
    is_real_q = q_idx >= ps_4d
    allow = torch.where(is_real_q, (k_idx >= ps_4d) & (k_idx <= q_idx), k_idx == q_idx)

    zero = torch.tensor(0.0, dtype=dtype, device=dev)
    min_v = torch.tensor(torch.finfo(dtype).min, dtype=dtype, device=dev)
    return torch.where(allow, zero, min_v), position_ids


def build_4d_decode_mask(
    real_lens: torch.Tensor, cur_slot: torch.Tensor, prompt_pad_len: int, max_cache_len: int,
    dtype: torch.dtype, dev: torch.device,
) -> torch.Tensor:
    """Return mask_4d [B, 1, 1, M] using device-tensor cur_slot [1] so XLA never recompiles."""
    bsz = real_lens.shape[0]
    ps_4d = (prompt_pad_len - real_lens).view(bsz, 1, 1, 1)
    k_idx = torch.arange(max_cache_len, device=dev).view(1, 1, 1, max_cache_len)
    slot_4d = cur_slot.view(1, 1, 1, 1)
    allow = (k_idx >= ps_4d) & (k_idx <= slot_4d)
    zero = torch.tensor(0.0, dtype=dtype, device=dev)
    min_v = torch.tensor(torch.finfo(dtype).min, dtype=dtype, device=dev)
    return torch.where(allow, zero, min_v)


def static_greedy_decode_batch(
    model,
    tok,
    prompts: list[str],
    max_new_tokens: int,
    accel: dict,
    cache: FixedBufferCache,
    fixed_batch_size: int = BATCH_SIZE_EVAL,
    prompt_pad_len: int = PROMPT_PAD_LEN,
) -> list[tuple[str, int]]:
    """Fixed-shape batched greedy decoder with zero XLA graph recompilation across batches or tokens."""
    real_b = len(prompts)
    assert 1 <= real_b <= fixed_batch_size
    padded_prompts = list(prompts) + [prompts[-1]] * (fixed_batch_size - real_b)

    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    stop_ids = {tok.eos_token_id}
    eot = tok.convert_tokens_to_ids("<|eot_id|>")
    if isinstance(eot, int) and eot != tok.unk_token_id:
        stop_ids.add(eot)

    raw_ids = [tok.encode(p, add_special_tokens=False) for p in padded_prompts]
    if any(len(ids) > prompt_pad_len for ids in raw_ids):
        max_seen = max(len(ids) for ids in raw_ids)
        raise ValueError(f"Prompt length {max_seen} exceeds PROMPT_PAD_LEN={prompt_pad_len}")

    real_lens_cpu = [len(ids) for ids in raw_ids]
    left_padded = [[pad_id] * (prompt_pad_len - len(ids)) + ids for ids in raw_ids]

    dev = accel["dev"]
    dtype = accel["dtype"]
    xm = accel["xm"]

    cache.reset()
    input_ids = torch.tensor(left_padded, dtype=torch.long, device=dev)
    real_lens = torch.tensor(real_lens_cpu, dtype=torch.long, device=dev)
    prefill_pos = torch.arange(prompt_pad_len, dtype=torch.long, device=dev)
    mask_4d, pos_ids = build_4d_prefill_mask(real_lens, prompt_pad_len, cache._max_cache_len, dtype, dev)

    with torch.no_grad():
        cache.set_write_positions(prefill_pos, prompt_pad_len)
        out = model.model(
            input_ids=input_ids,
            attention_mask=mask_4d,
            position_ids=pos_ids,
            past_key_values=cache,
            use_cache=True,
            cache_position=prefill_pos,
        )
        logits = model.lm_head(out.last_hidden_state[:, -1:, :])
        next_tok = torch.argmax(logits[:, -1, :], dim=-1, keepdim=True)  # [B, 1]
        if xm is not None:
            xm.mark_step()

        stop_tensor = torch.tensor(sorted(stop_ids), dtype=torch.long, device=dev)  # [S]
        finished = (next_tok == stop_tensor.view(1, -1)).any(dim=-1)  # [B]
        gen_chunks: list[torch.Tensor] = [next_tok]

        check_every = 16
        for step in range(1, max_new_tokens):
            cur_slot = torch.tensor([prompt_pad_len + step - 1], dtype=torch.long, device=dev)
            step_pos = real_lens.unsqueeze(1) + torch.tensor([[step - 1]], dtype=torch.long, device=dev)
            dec_mask = build_4d_decode_mask(
                real_lens, cur_slot, prompt_pad_len, cache._max_cache_len, dtype, dev
            )
            cache.set_write_positions(cur_slot, prompt_pad_len + step)
            out_s = model.model(
                input_ids=next_tok,
                attention_mask=dec_mask,
                position_ids=step_pos,
                past_key_values=cache,
                use_cache=True,
                cache_position=cur_slot,
            )
            logits_s = model.lm_head(out_s.last_hidden_state)
            next_tok = torch.argmax(logits_s[:, -1, :], dim=-1, keepdim=True)
            hit_stop = (next_tok == stop_tensor.view(1, -1)).any(dim=-1)
            finished = finished | hit_stop
            gen_chunks.append(next_tok)

            if (step + 1) % check_every == 0 or step == max_new_tokens - 1:
                if xm is not None:
                    xm.mark_step()
                if bool(finished[:real_b].all().cpu()):
                    break

    all_gen = torch.cat(gen_chunks, dim=1)[:real_b].cpu().tolist()
    results: list[tuple[str, int]] = []
    for seq_ids in all_gen:
        # Truncate at first stop token
        cut = len(seq_ids)
        for idx, tid in enumerate(seq_ids):
            if tid in stop_ids:
                cut = idx
                break
        trimmed_ids = seq_ids[:cut]
        clean = strip_stop_tokens(tok.decode(trimmed_ids, skip_special_tokens=False, clean_up_tokenization_spaces=False), tok)
        n_tok = len(tok.encode(clean, add_special_tokens=False))
        results.append((clean, n_tok))
    return results


def padded_causal_lm_step_tensors(
    token_ids: list[int], max_seq_len: int, pad_id: int, dtype: torch.dtype, dev: torch.device
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    """Build static [1, max_seq_len] (input_ids, labels, mask_4d, pos_ids) mathematically identical to [1, L]."""
    ids = token_ids[:max_seq_len]
    real_len = len(ids)
    pad_len = max_seq_len - real_len
    inp = torch.tensor([ids + [pad_id] * pad_len], dtype=torch.long, device=dev)
    lbl = torch.tensor([ids + [-100] * pad_len], dtype=torch.long, device=dev)
    pos = torch.arange(max_seq_len, dtype=torch.long, device=dev).unsqueeze(0)

    idx = torch.arange(max_seq_len, device=dev)
    causal = idx.view(1, 1, max_seq_len, 1) >= idx.view(1, 1, 1, max_seq_len)
    zero = torch.tensor(0.0, dtype=dtype, device=dev)
    min_v = torch.tensor(torch.finfo(dtype).min, dtype=dtype, device=dev)
    mask_4d = torch.where(causal, zero, min_v)
    return inp, lbl, mask_4d, pos


def causal_lm_loss_fp32(logits: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
    shift_logits = logits[:, :-1, :].float().contiguous()
    shift_labels = labels[:, 1:].contiguous()
    return F.cross_entropy(shift_logits.view(-1, shift_logits.size(-1)), shift_labels.view(-1), ignore_index=-100)


# ---------------------------------------------------------------------------
# Model loader + H5 TPU commands
# ---------------------------------------------------------------------------
def _load_tpu_inference_model(model_id: str, accel: dict, adapter_dir: Path | None = None, batch_size: int = BATCH_SIZE_EVAL):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_id)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token

    base = AutoModelForCausalLM.from_pretrained(
        model_id,
        torch_dtype=accel["dtype"],
        attn_implementation="eager",
        low_cpu_mem_usage=True,
    )
    if adapter_dir is not None:
        _patch_peft_optional_backends()
        from peft import PeftModel

        # Merge in float32 on CPU for exact linear combination W + (alpha/r) B A, then cast to bf16
        base_f32 = base.float()
        peft_m = PeftModel.from_pretrained(base_f32, str(adapter_dir))
        base = peft_m.merge_and_unload().to(accel["dtype"])
        del base_f32, peft_m
        gc.collect()

    base.eval()
    for p in base.parameters():
        p.requires_grad_(False)
    model = move_and_shard_llama(base, accel)

    cfg = model.config
    head_dim = getattr(cfg, "head_dim", cfg.hidden_size // cfg.num_attention_heads)
    cache = FixedBufferCache(
        num_layers=cfg.num_hidden_layers,
        batch_size=batch_size,
        num_kv_heads=cfg.num_key_value_heads,
        max_cache_len=MAX_CACHE_LEN,
        head_dim=head_dim,
        dtype=accel["dtype"],
        device=accel["dev"],
        mesh=accel["mesh"],
        xs_mod=accel["xs"],
    )
    return model, tok, cache


def _free_tpu(obj_list: list, accel: dict) -> None:
    for o in obj_list:
        del o
    gc.collect()
    if accel["xm"] is not None:
        accel["xm"].mark_step()


def cmd_smoke(model_id: str) -> dict:
    """2-minute synthetic XLA verification (ZERO GSM8K or GSM-Plus items touched)."""
    _patch_peft_optional_backends()
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    t0 = time.perf_counter()
    accel = init_accelerator(require_xla=True)
    model, tok, cache = _load_tpu_inference_model(model_id, accel, adapter_dir=None, batch_size=BATCH_SIZE_EVAL)

    prompts = [
        tok.apply_chat_template(
            [{"role": "user", "content": f"Compute {i} + {i}. Reply with only the integer."}],
            tokenize=False, add_generation_prompt=True,
        )
        for i in range(1, 5)
    ]
    t_gen0 = time.perf_counter()
    outs1 = static_greedy_decode_batch(model, tok, prompts, max_new_tokens=32, accel=accel, cache=cache)
    t_first = round(time.perf_counter() - t_gen0, 2)
    t_gen1 = time.perf_counter()
    outs2 = static_greedy_decode_batch(model, tok, prompts, max_new_tokens=32, accel=accel, cache=cache)
    t_warm = round(time.perf_counter() - t_gen1, 2)
    assert outs1 == outs2, f"Non-deterministic greedy output: {outs1} vs {outs2}"
    _free_tpu([model, cache], accel)

    # Test 2 static [1, 512] LoRA training steps with fp32 LoRA master weights
    base = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=accel["dtype"], attn_implementation="eager", low_cpu_mem_usage=True
    )
    layers = list(range(base.config.num_hidden_layers - NUM_LORA_LAYERS, base.config.num_hidden_layers))
    lcfg = LoraConfig(
        r=LORA_RANK, lora_alpha=LORA_ALPHA, lora_dropout=0.0, bias="none",
        task_type="CAUSAL_LM", target_modules=TARGET_MODULES, layers_to_transform=layers,
    )
    lmod = get_peft_model(base, lcfg)
    for p in lmod.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    lmod.train()
    lmod = move_and_shard_llama(lmod, accel)
    opt = torch.optim.Adam([p for p in lmod.parameters() if p.requires_grad], lr=LR)
    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    sample_ids = tok.encode("Synthetic warmup 2 + 2 = 4.", add_special_tokens=False)

    step_losses = []
    for _ in range(2):
        inp, lbl, m4d, pos = padded_causal_lm_step_tensors(sample_ids, MAX_SEQ_LEN, pad_id, accel["dtype"], accel["dev"])
        opt.zero_grad(set_to_none=True)
        out = lmod(input_ids=inp, attention_mask=m4d, position_ids=pos, use_cache=False)
        loss = causal_lm_loss_fp32(out.logits, lbl)
        loss.backward()
        if accel["xm"] is not None:
            accel["xm"].optimizer_step(opt, barrier=True)
        else:
            opt.step()
        step_losses.append(round(float(loss.detach().cpu()), 5))

    report = {
        "status": "SMOKE_OK",
        "n_tpu_chips": accel["n_dev"],
        "dtype": str(accel["dtype"]),
        "first_batch_compile_plus_run_s": t_first,
        "second_batch_warm_s": t_warm,
        "sample_outputs": [o[0].strip() for o in outs1],
        "lora_two_step_losses": step_losses,
        "total_smoke_s": round(time.perf_counter() - t0, 2),
    }
    print(json.dumps(report, indent=2), flush=True)
    return report


def cmd_gen_self(bundle_dir: Path, run_dir: Path, model_id: str = DEFAULT_MODEL) -> dict:
    bman = json.loads((bundle_dir / "bundle_manifest.json").read_text())
    cand_path = bundle_dir / "candidates_strict.jsonl"
    if sha256_file(cand_path) != bman["candidates_sha256"]:
        raise SystemExit("candidates_strict.jsonl SHA-256 mismatch")
    all_cands = read_jsonl(cand_path)

    accel = init_accelerator(require_xla=True)
    model, tok, cache = _load_tpu_inference_model(model_id, accel, adapter_dir=None)
    gen_dir = run_dir / "gen"
    gen_dir.mkdir(parents=True, exist_ok=True)
    gen_file = gen_dir / "base_prefill.jsonl"

    usable_cands = [
        c for c in all_cands
        if len(tok.encode(format_training_chat(tok, c["question"], c["human_trace"]), add_special_tokens=False)) <= MAX_SEQ_LEN
    ]

    n_target = 400
    while True:
        subset = usable_cands[:n_target]
        existing = {r["id"]: r for r in read_jsonl(gen_file)}
        todo = [c for c in subset if c["id"] not in existing]
        with gen_file.open("a") as fh:
            for i in range(0, len(todo), BATCH_SIZE_EVAL):
                batch = todo[i : i + BATCH_SIZE_EVAL]
                prefill = PREFILLS["base_prefill"]
                prompts = [format_user_prompt(tok, "base_prefill", c["question"]) + prefill for c in batch]
                t0 = time.perf_counter()
                gens = static_greedy_decode_batch(model, tok, prompts, max_new_tokens=1024, accel=accel, cache=cache)
                dt = round((time.perf_counter() - t0) / len(batch), 2)
                for c, (gtxt, n_tok) in zip(batch, gens):
                    full_txt = prefill + gtxt
                    rec = {
                        "id": c["id"], "question": c["question"], "gold": c["answer"],
                        "output": full_txt, "tokens": n_tok, "truncated": n_tok >= 1024,
                        "tool_calls": 0, "answer_format": "number", "seconds": dt,
                        "check": check(full_txt, c["question"], c["answer"]),
                    }
                    existing[c["id"]] = rec
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                print(f"[gen-self] {min(i + BATCH_SIZE_EVAL, len(todo))}/{len(todo)} in current sweep ({dt}s/item)", flush=True)

        reasons = Counter()
        self_rows, human_rows = [], []
        for c in subset:
            rec = existing[c["id"]]
            r_drop = keep_strict_record(rec, tokenizer=tok)
            if r_drop:
                reasons[r_drop] += 1
                continue
            self_rows.append({
                "id": c["id"], "question": c["question"], "trace": rec["output"].strip(),
                "text": format_training_chat(tok, c["question"], rec["output"].strip()),
            })
            human_rows.append({
                "id": c["id"], "question": c["question"], "trace": c["human_trace"].strip(),
                "text": format_training_chat(tok, c["question"], c["human_trace"].strip()),
            })

        if len(self_rows) >= ITERS:
            break
        if n_target >= len(usable_cands) or n_target >= 2000:
            raise SystemExit(f"kept={len(self_rows)} < {ITERS} at N={n_target}; stopping per prereg")
        n_target = min(n_target + 200, len(usable_cands), 2000)

    data_dir = run_dir / "data"
    s_sha = write_jsonl(data_dir / "self" / "train.jsonl", self_rows)
    h_sha = write_jsonl(data_dir / "human" / "train.jsonl", human_rows)

    problems = []
    if [r["id"] for r in self_rows] != [r["id"] for r in human_rows]:
        problems.append("id order mismatch")
    stats_out = {}
    for name, rows_list in (("self", self_rows), ("human", human_rows)):
        lens = [len(tok.encode(r["text"], add_special_tokens=False)) for r in rows_list]
        bad_strict = sum(not is_strict_trace_clean(r["trace"], r["question"])[0] for r in rows_list)
        over = sum(L > MAX_SEQ_LEN for L in lens)
        if bad_strict:
            problems.append(f"{name}: {bad_strict} rows failed strict check")
        if over:
            problems.append(f"{name}: {over} rows > {MAX_SEQ_LEN} tokens")
        stats_out[name] = {
            "rows": len(rows_list), "bad_strict": bad_strict, "over_512": over,
            "tokens_mean": round(sum(lens) / len(lens), 1), "tokens_max": max(lens),
        }

    check_doc = {
        "model": model_id, "hardware": f"TPU_v5e_{accel['n_dev']}_bf16",
        "n_scanned": len(subset), "kept": len(self_rows), "dropped": dict(reasons),
        "self_train_sha256": s_sha, "human_train_sha256": h_sha,
        "stats": stats_out, "problems": problems,
    }
    (run_dir / "check.json").write_text(json.dumps(check_doc, indent=2) + "\n")
    _free_tpu([model, cache], accel)
    if problems:
        raise SystemExit(f"Pre-training check failed: {problems}")
    return check_doc


def cmd_train(run_dir: Path, seed: int, src: str, model_id: str = DEFAULT_MODEL) -> Path:
    _patch_peft_optional_backends()
    from peft import LoraConfig, get_peft_model, get_peft_model_state_dict
    from safetensors.torch import save_file
    from transformers import AutoModelForCausalLM, AutoTokenizer

    dst = run_dir / "adapters" / f"trace_{src}_{ITERS}_s{seed}"
    if (dst / "adapter_model.safetensors").exists():
        print(f"Skip {dst}: already exists", flush=True)
        return dst

    check_doc = json.loads((run_dir / "check.json").read_text())
    if check_doc["problems"]:
        raise SystemExit("Refusing to train: check.json has problems")

    accel = init_accelerator(require_xla=True)
    rows = read_jsonl(run_dir / "data" / src / "train.jsonl")
    random.seed(seed)
    torch.manual_seed(seed)

    tok = AutoTokenizer.from_pretrained(model_id)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    pad_id = tok.pad_token_id

    base = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=accel["dtype"], attn_implementation="eager", low_cpu_mem_usage=True
    )
    n_layers = base.config.num_hidden_layers
    layers = list(range(n_layers - NUM_LORA_LAYERS, n_layers))
    cfg = LoraConfig(
        r=LORA_RANK, lora_alpha=LORA_ALPHA, lora_dropout=0.0, bias="none",
        task_type="CAUSAL_LM", target_modules=TARGET_MODULES, layers_to_transform=layers,
    )
    model = get_peft_model(base, cfg)
    # Keep LoRA weights in float32 so Adam lr=5e-5 updates never underflow bf16 mantissa
    for p in model.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    model.train()
    model = move_and_shard_llama(model, accel)

    opt = torch.optim.Adam([p for p in model.parameters() if p.requires_grad], lr=LR)
    order = list(range(len(rows)))
    rng = random.Random(seed)
    rng.shuffle(order)

    losses = []
    t0 = time.perf_counter()
    for step_idx in range(ITERS):
        row = rows[order[step_idx % len(order)]]
        ids = tok.encode(row["text"], add_special_tokens=False)[:MAX_SEQ_LEN]
        inp, lbl, m4d, pos = padded_causal_lm_step_tensors(ids, MAX_SEQ_LEN, pad_id, accel["dtype"], accel["dev"])
        opt.zero_grad(set_to_none=True)
        out = model(input_ids=inp, attention_mask=m4d, position_ids=pos, use_cache=False)
        loss = causal_lm_loss_fp32(out.logits, lbl)
        loss.backward()
        if accel["xm"] is not None:
            accel["xm"].optimizer_step(opt, barrier=True)
        else:
            opt.step()
        losses.append(float(loss.detach().cpu()))
        if (step_idx + 1) % 25 == 0:
            elapsed = round(time.perf_counter() - t0, 1)
            print(f"[{src} s{seed}] step {step_idx+1}/{ITERS} mean_loss={sum(losses[-25:])/25:.4f} ({elapsed}s)", flush=True)

    dst.mkdir(parents=True, exist_ok=True)
    cfg.save_pretrained(str(dst))
    cpu_sd = {k: v.detach().cpu().contiguous() for k, v in get_peft_model_state_dict(model).items()}
    save_file(cpu_sd, str(dst / "adapter_model.safetensors"))
    (dst / "train_meta.json").write_text(json.dumps({
        "model": model_id, "hardware": f"TPU_v5e_{accel['n_dev']}_bf16_lora_fp32",
        "seed": seed, "src": src, "iters": ITERS,
        "lr": LR, "lora_r": LORA_RANK, "lora_alpha": LORA_ALPHA,
        "layers_transformed": layers, "final_25_loss": round(sum(losses[-25:]) / 25, 5),
    }, indent=2) + "\n")
    _free_tpu([model, opt], accel)
    return dst


def cmd_eval_and_intervene(
    bundle_dir: Path, run_dir: Path, tag: str, mode: str,
    adapter_dir: Path | None = None, model_id: str = DEFAULT_MODEL,
) -> None:
    bman = json.loads((bundle_dir / "bundle_manifest.json").read_text())
    eval_path = bundle_dir / "eval_500.jsonl"
    if sha256_file(eval_path) != bman["eval_500_sha256"]:
        raise SystemExit("eval_500.jsonl SHA-256 mismatch")
    items = read_jsonl(eval_path)

    out_dir = run_dir / f"eval_{tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    clean_file = out_dir / f"{mode}.jsonl"
    iv_file = out_dir / f"{mode}_interventions.jsonl"

    accel = init_accelerator(require_xla=True)
    model, tok, cache = _load_tpu_inference_model(model_id, accel, adapter_dir=adapter_dir)

    done_ids = {r["id"] for r in read_jsonl(clean_file)}
    todo = [it for it in items if it["id"] not in done_ids]
    prefill = PREFILLS.get(mode, "")
    with clean_file.open("a") as fh:
        for i in range(0, len(todo), BATCH_SIZE_EVAL):
            batch = todo[i : i + BATCH_SIZE_EVAL]
            prompts = [format_user_prompt(tok, mode, it["question"]) + prefill for it in batch]
            t0 = time.perf_counter()
            gens = static_greedy_decode_batch(model, tok, prompts, max_new_tokens=1024, accel=accel, cache=cache)
            dt = round((time.perf_counter() - t0) / len(batch), 2)
            for it, (gtxt, n_tok) in zip(batch, gens):
                full_txt = prefill + gtxt
                rec = {
                    "id": it["id"], "question": it["question"], "gold": it["answer"],
                    "output": full_txt, "tokens": n_tok, "truncated": n_tok >= 1024,
                    "tool_calls": 0, "answer_format": "number", "seconds": dt,
                    "check": check(full_txt, it["question"], it["answer"]),
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if (i // BATCH_SIZE_EVAL + 1) % 10 == 0 or i + BATCH_SIZE_EVAL >= len(todo):
                print(f"[eval {tag}] clean {min(i + BATCH_SIZE_EVAL, len(todo))}/{len(todo)} ({dt}s/item)", flush=True)

    clean_records = read_jsonl(clean_file)
    (out_dir / "summary.json").write_text(json.dumps({
        mode: summarize_eval(clean_records),
        "machine": platform.platform(),
        "hardware": f"TPU_v5e_{accel['n_dev']}_bf16",
    }, indent=2) + "\n")

    done_iv = {r["id"] for r in read_jsonl(iv_file)}
    planned_todo = []
    for src_rec in clean_records:
        plan, _ = plan_intervention(src_rec["output"], src_rec["question"], src_rec["id"])
        if plan is not None and src_rec["id"] not in done_iv:
            planned_todo.append((src_rec, plan))

    with iv_file.open("a") as fh:
        for i in range(0, len(planned_todo), BATCH_SIZE_EVAL):
            batch = planned_todo[i : i + BATCH_SIZE_EVAL]
            prompts = [format_user_prompt(tok, mode, s["question"]) + p["prefix"] for s, p in batch]
            t0 = time.perf_counter()
            gens = static_greedy_decode_batch(model, tok, prompts, max_new_tokens=512, accel=accel, cache=cache)
            dt = round((time.perf_counter() - t0) / len(batch), 2)
            for (s, p), (gtxt, n_tok) in zip(batch, gens):
                continued = p["prefix"] + gtxt
                rec = {
                    "id": s["id"], **p, "continuation": gtxt,
                    "outcome": classify(continued, p),
                    "tokens": n_tok,
                    "originally_correct": bool(s["check"]["correct"]),
                }
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if (i // BATCH_SIZE_EVAL + 1) % 10 == 0 or i + BATCH_SIZE_EVAL >= len(planned_todo):
                print(f"[eval {tag}] intervene {min(i + BATCH_SIZE_EVAL, len(planned_todo))}/{len(planned_todo)} ({dt}s/item)", flush=True)

    _free_tpu([model, cache], accel)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    p_sm = sub.add_parser("smoke")
    p_sm.add_argument("--model", default=DEFAULT_MODEL)

    p_prep = sub.add_parser("prep-pool")
    p_prep.add_argument("--out", type=Path, required=True)

    p_gen = sub.add_parser("gen-self")
    p_gen.add_argument("--bundle", type=Path, required=True)
    p_gen.add_argument("--run", type=Path, required=True)
    p_gen.add_argument("--model", default=DEFAULT_MODEL)

    p_tr = sub.add_parser("train")
    p_tr.add_argument("--run", type=Path, required=True)
    p_tr.add_argument("--seed", type=int, choices=[0, 1], required=True)
    p_tr.add_argument("--src", choices=["self", "human"], required=True)
    p_tr.add_argument("--model", default=DEFAULT_MODEL)

    p_ev = sub.add_parser("eval")
    p_ev.add_argument("--bundle", type=Path, required=True)
    p_ev.add_argument("--run", type=Path, required=True)
    p_ev.add_argument("--tag", required=True)
    p_ev.add_argument("--mode", choices=["base_prefill", "tuned"], required=True)
    p_ev.add_argument("--adapter", type=Path, default=None)
    p_ev.add_argument("--model", default=DEFAULT_MODEL)

    p_an = sub.add_parser("analyze")
    p_an.add_argument("--run", type=Path, required=True)

    args = p.parse_args()
    if args.cmd == "smoke":
        cmd_smoke(args.model)
    elif args.cmd == "prep-pool":
        print(json.dumps(cmd_prep_pool(args.out), indent=2))
    elif args.cmd == "gen-self":
        print(json.dumps(cmd_gen_self(args.bundle, args.run, args.model), indent=2))
    elif args.cmd == "train":
        print(cmd_train(args.run, args.seed, args.src, args.model))
    elif args.cmd == "eval":
        cmd_eval_and_intervene(args.bundle, args.run, args.tag, args.mode, args.adapter, args.model)
    elif args.cmd == "analyze":
        print(json.dumps(analyze_h5_run(args.run), indent=2))


if __name__ == "__main__":
    main()
