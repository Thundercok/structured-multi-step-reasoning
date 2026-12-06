"""SLSC Phase 4: Zero-shot OOD evaluation of Base vs Phase 3b DAPO adapters on OpenToM (N=500)."""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from slsc.runtime import (
    parse_events_json,
    replay_events,
    whole_structure_vote,
)


def exact_mcnemar_p(only_a: int, only_b: int) -> float:
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2**n)
    return min(1.0, 2.0 * tail)

OPENTOM_SYSTEM_PROMPT = (
    "You are a precise state-transition extractor for multi-party stories.\n"
    "Given a numbered story, a list of candidate characters, and a target event,\n"
    "output ONLY valid JSON with two keys:\n"
    '  "present_init": list of character names already present at the scene at turn 0,\n'
    '  "events": list of objects {"turn": int, "type": "join"|"leave"|"inform", "agent": str}.\n'
    "Rules:\n"
    "- Use ONLY character names from the provided candidate list.\n"
    '- Emit "leave" at the exact turn where a character exits or is away from the scene.\n'
    '- Emit "join" at the exact turn where an absent character arrives or returns.\n'
    '- Emit "inform" ONLY on the 1-2 specific turns where the target object-movement happens (use the mover as agent) or someone tells another character about it.\n'
    "- Output valid JSON ONLY. No explanation, no markdown fences."
)


def split_sentences(narrative: str) -> list[str]:
    clean = re.sub(r"\s+", " ", narrative.strip())
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+", clean)
    return [p.strip() for p in parts if p.strip()]


def extract_perspective_char(question_text: str, candidates: list[str]) -> str:
    m = re.search(r"From\s+([A-Za-z][A-Za-z' -]+?)'s\s+perspective", question_text)
    if m:
        name = m.group(1).strip()
        for c in candidates:
            if c.lower() == name.lower():
                return c
        return name
    for c in candidates:
        if c.lower() in question_text.lower():
            return c
    return candidates[0] if candidates else ""


def sample_opentom_binary(opentom_path: Path, seed: int = 42) -> list[dict[str, Any]]:
    """Deterministic stratified N=500 sample of OpenToM location-fo binary items."""
    raw = json.loads(opentom_path.read_text(encoding="utf-8"))
    strata: dict[tuple[str, bool], list[dict[str, Any]]] = {
        ("No", True): [],
        ("No", False): [],
        ("Yes", False): [],
    }
    for idx, item in enumerate(raw):
        q = item.get("question") or {}
        if q.get("type") != "location-fo":
            continue
        ans = q.get("answer")
        obs = bool(item.get("observed"))
        key = (ans, obs)
        if key not in strata:
            continue
        pi = item.get("plot_info") or {}
        mover = str(pi.get("mover") or "").strip()
        observer = str(pi.get("observer") or "").strip()
        eoi = str(pi.get("eoi") or "").strip()
        orig = str(pi.get("original_place") or "").strip()
        dest = str(pi.get("move_to_place") or "").strip()
        chars = [c for c in (mover, observer) if c]
        target_char = extract_perspective_char(str(q.get("question") or ""), chars)
        strata[key].append(
            {
                "item_id": f"opentom_{idx}",
                "narrative": str(item.get("narrative") or ""),
                "sentences": split_sentences(str(item.get("narrative") or "")),
                "characters": chars,
                "target_char": target_char,
                "topic": f"{eoi} moved from {orig} to {dest}",
                "question": str(q.get("question") or ""),
                "gold_answer": ans,  # "Yes" (still at initial -> does NOT know move) or "No" (knows move)
                "observed": obs,
                "stratum": f"{ans}_obs{int(obs)}",
            }
        )

    rng = random.Random(seed)
    targets = {("No", True): 200, ("No", False): 150, ("Yes", False): 150}
    sampled: list[dict[str, Any]] = []
    for k, want in targets.items():
        pool = list(strata[k])
        rng.shuffle(pool)
        sampled.extend(pool[:want])
    rng.shuffle(sampled)
    return sampled


def build_opentom_prompt(item: dict[str, Any]) -> str:
    turns = "\n".join(f"[{i}] {s}" for i, s in enumerate(item["sentences"]))
    chars_s = ", ".join(item["characters"])
    return (
        f"Candidate characters: {chars_s}\n"
        f"Target event: {item['topic']}\n\n"
        f"Story:\n{turns}\n\n"
        f"Output JSON with present_init and events:"
    )


def score_opentom_from_events(raw_outputs: list[str], item: dict[str, Any]) -> dict[str, Any]:
    """Deterministically replay k=1 and k=5 outputs via slsc.runtime and score against gold Yes/No."""
    target = item["target_char"]
    gold = item["gold_answer"]
    chars = item["characters"]
    valid_set = set(chars)

    max_turn = max(1, len(item["sentences"]))
    parsed_list = [parse_events_json(txt, valid_agents=valid_set, max_turn=max_turn) for txt in raw_outputs]
    nonempty = sum(1 for evs in parsed_list if evs)

    # k=1 (first / greedy sample)
    res1 = replay_events(parsed_list[0], chars)
    knows1 = target in res1.knowers
    pred1 = "No" if knows1 else "Yes"

    # k=5 whole_structure_vote + per-character epistemic consensus support
    best_knowers, _ = whole_structure_vote(parsed_list, chars)
    knows5 = target in best_knowers
    pred5 = "No" if knows5 else "Yes"
    agree_cnt = sum(1 for p in parsed_list if (target in replay_events(p, chars).knowers) == knows5)
    support = agree_cnt / max(1, len(parsed_list))
    ep_label = "verified" if support >= 0.8 else "low"

    return {
        "item_id": item["item_id"],
        "stratum": item["stratum"],
        "gold": gold,
        "k1_pred": pred1,
        "k1_correct": pred1 == gold,
        "k5_pred": pred5,
        "k5_correct": pred5 == gold,
        "k5_label": ep_label,
        "k5_support": round(support, 3),
        "parse_nonempty": nonempty / max(1, len(raw_outputs)),
    }


def summarize_eval(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    k1_c = sum(1 for r in rows if r["k1_correct"])
    k5_c = sum(1 for r in rows if r["k5_correct"])
    ver = [r for r in rows if r["k5_label"] == "verified"]
    low = [r for r in rows if r["k5_label"] != "verified"]
    ver_err = sum(1 for r in ver if not r["k5_correct"]) / max(1, len(ver))
    low_err = sum(1 for r in low if not r["k5_correct"]) / max(1, len(low))

    fb = [r for r in rows if r["gold"] == "Yes"]
    tb = [r for r in rows if r["gold"] == "No"]
    return {
        "n": n,
        "parse_nonempty_rate": round(sum(r["parse_nonempty"] for r in rows) / max(1, n), 4),
        "k1_acc": {"correct": k1_c, "total": n, "rate": round(k1_c / max(1, n), 4)},
        "k5_acc": {"correct": k5_c, "total": n, "rate": round(k5_c / max(1, n), 4)},
        "calibration_k5": {
            "verified_n": len(ver),
            "verified_err": round(ver_err, 4),
            "low_n": len(low),
            "low_err": round(low_err, 4),
            "err_gap_low_minus_verified": round(low_err - ver_err, 4),
        },
        "false_belief_Yes": {
            "n": len(fb),
            "k1_rate": round(sum(1 for r in fb if r["k1_correct"]) / max(1, len(fb)), 4),
            "k5_rate": round(sum(1 for r in fb if r["k5_correct"]) / max(1, len(fb)), 4),
        },
        "true_belief_No": {
            "n": len(tb),
            "k1_rate": round(sum(1 for r in tb if r["k1_correct"]) / max(1, len(tb)), 4),
            "k5_rate": round(sum(1 for r in tb if r["k5_correct"]) / max(1, len(tb)), 4),
        },
    }


def compare_mcnemar(rows_a: list[dict[str, Any]], rows_b: list[dict[str, Any]], key: str) -> dict[str, Any]:
    only_a = only_b = a_c = b_c = 0
    for ra, rb in zip(rows_a, rows_b):
        va, vb = bool(ra[key]), bool(rb[key])
        a_c += int(va)
        b_c += int(vb)
        if va and not vb:
            only_a += 1
        elif vb and not va:
            only_b += 1
    n = len(rows_a)
    return {
        "n": n,
        "a": a_c,
        "b": b_c,
        "only_a": only_a,
        "only_b": only_b,
        "diff": round((a_c - b_c) / max(1, n), 4),
        "p": round(exact_mcnemar_p(only_a, only_b), 6),
    }


def _sample_next_token(logits_2d, do_sample: bool, temperature: float = 0.7, top_p: float = 0.9):
    """Static-shape greedy or nucleus (top-p) sampling safe for both CPU/GPU and XLA TPU."""
    import torch

    if not do_sample:
        return torch.argmax(logits_2d, dim=-1, keepdim=True)
    scaled = logits_2d.float() / max(1e-5, float(temperature))
    probs = torch.softmax(scaled, dim=-1)
    sorted_probs, sorted_idx = torch.sort(probs, dim=-1, descending=True)
    cum_probs = torch.cumsum(sorted_probs, dim=-1)
    mask = (cum_probs - sorted_probs) > top_p
    sorted_probs = torch.where(mask, torch.zeros_like(sorted_probs), sorted_probs)
    sorted_probs = sorted_probs / sorted_probs.sum(dim=-1, keepdim=True).clamp(min=1e-12)
    sampled_pos = torch.multinomial(sorted_probs, num_samples=1)
    return torch.gather(sorted_idx, -1, sampled_pos)


try:
    from transformers.cache_utils import Cache as _HFCacheBase
except Exception:
    _HFCacheBase = object


class _FixedBufferCache(_HFCacheBase):
    """Version-proof static KV cache with explicit device-tensor write index for zero XLA recompilation."""

    def __init__(
        self,
        num_layers: int,
        batch_size: int,
        num_kv_heads: int,
        max_cache_len: int,
        head_dim: int,
        dtype,
        device,
        mesh=None,
        xs_mod=None,
    ) -> None:
        import torch

        self.layers: list[Any] = []
        self.num_layers = num_layers
        self._max_cache_len = max_cache_len
        self.keys: list[Any] = []
        self.values: list[Any] = []
        for _ in range(num_layers):
            k = torch.zeros((batch_size, num_kv_heads, max_cache_len, head_dim), dtype=dtype, device=device)
            v = torch.zeros((batch_size, num_kv_heads, max_cache_len, head_dim), dtype=dtype, device=device)
            if mesh is not None and xs_mod is not None:
                xs_mod.mark_sharding(k, mesh, (None, "model", None, None))
                xs_mod.mark_sharding(v, mesh, (None, "model", None, None))
            self.keys.append(k)
            self.values.append(v)
        self.write_positions = None
        self._seen_tokens = 0

    def reset(self) -> None:
        for k, v in zip(self.keys, self.values):
            k.zero_()
            v.zero_()
        self._seen_tokens = 0
        self.write_positions = None

    def set_write_positions(self, pos, seen_after: int) -> None:
        self.write_positions = pos
        self._seen_tokens = seen_after

    def update(self, key_states, value_states, layer_idx: int, cache_kwargs=None):
        self.keys[layer_idx].index_copy_(2, self.write_positions, key_states)
        self.values[layer_idx].index_copy_(2, self.write_positions, value_states)
        return self.keys[layer_idx], self.values[layer_idx]

    def get_seq_length(self, layer_idx: int = 0) -> int:
        return self._seen_tokens

    def get_max_cache_shape(self) -> int:
        return self._max_cache_len

    def get_max_length(self) -> int:
        return self._max_cache_len

    def get_mask_sizes(self, cache_position, layer_idx: int = 0) -> tuple[int, int]:
        return self._max_cache_len, 0


def _init_tpu_accel() -> dict[str, Any]:
    import numpy as np
    import torch
    import torch_xla.core.xla_model as xm
    import torch_xla.distributed.spmd as xs
    import torch_xla.runtime as xr

    xr.use_spmd()
    n_dev = xr.global_runtime_device_count()
    dev = xm.xla_device()
    mesh = xs.Mesh(np.arange(n_dev), (n_dev,), ("model",)) if n_dev > 1 else None
    print(f"[XLA] Initialized SPMD across {n_dev} TPU chips (device={dev})", flush=True)
    return {"is_xla": True, "dev": dev, "n_dev": n_dev, "xm": xm, "xs": xs, "mesh": mesh, "dtype": torch.bfloat16}


def _move_and_shard_qwen(model, accel: dict[str, Any]):
    dev = accel["dev"]
    mesh = accel["mesh"]
    xs = accel["xs"]
    xm = accel["xm"]
    col_parallel = {"q_proj", "k_proj", "v_proj", "gate_proj", "up_proj", "embed_tokens", "lm_head"}
    row_parallel = {"o_proj", "down_proj"}
    for name, param in model.named_parameters():
        leaf = name.split(".")[-2] if "." in name else name
        param.data = param.data.to(dev)
        if mesh is not None and xs is not None and param.ndim == 2:
            if leaf in col_parallel and param.shape[0] % accel["n_dev"] == 0:
                xs.mark_sharding(param.data, mesh, ("model", None))
            elif leaf in row_parallel and param.shape[1] % accel["n_dev"] == 0:
                xs.mark_sharding(param.data, mesh, (None, "model"))
    for _, buf in model.named_buffers():
        buf.data = buf.data.to(dev)
    if xm is not None:
        xm.mark_step()
    return model


def _build_4d_prefill_mask(real_lens, prompt_pad_len: int, max_cache_len: int, dtype, dev):
    import torch

    bsz = real_lens.shape[0]
    pad_start = prompt_pad_len - real_lens
    p_idx = torch.arange(prompt_pad_len, device=dev)
    valid_prompt = p_idx.unsqueeze(0) >= pad_start.unsqueeze(1)
    position_ids = (valid_prompt.long().cumsum(dim=-1) - 1).clamp(min=0)
    q_idx = p_idx.view(1, 1, prompt_pad_len, 1)
    k_idx = torch.arange(max_cache_len, device=dev).view(1, 1, 1, max_cache_len)
    ps_4d = pad_start.view(bsz, 1, 1, 1)
    is_real_q = q_idx >= ps_4d
    allow = torch.where(is_real_q, (k_idx >= ps_4d) & (k_idx <= q_idx), k_idx == q_idx)
    zero = torch.tensor(0.0, dtype=dtype, device=dev)
    min_v = torch.tensor(torch.finfo(dtype).min, dtype=dtype, device=dev)
    return torch.where(allow, zero, min_v), position_ids


def _build_4d_decode_mask(real_lens, cur_slot, prompt_pad_len: int, max_cache_len: int, dtype, dev):
    import torch

    bsz = real_lens.shape[0]
    ps_4d = (prompt_pad_len - real_lens).view(bsz, 1, 1, 1)
    k_idx = torch.arange(max_cache_len, device=dev).view(1, 1, 1, max_cache_len)
    slot_4d = cur_slot.view(1, 1, 1, 1)
    allow = (k_idx >= ps_4d) & (k_idx <= slot_4d)
    zero = torch.tensor(0.0, dtype=dtype, device=dev)
    min_v = torch.tensor(torch.finfo(dtype).min, dtype=dtype, device=dev)
    return torch.where(allow, zero, min_v)


def _static_decode_batch(
    model,
    tok,
    prompts: list[str],
    max_new_tokens: int,
    accel: dict[str, Any],
    cache: _FixedBufferCache,
    fixed_batch_size: int = 16,
    prompt_pad_len: int = 1024,
    do_sample: bool = False,
    temperature: float = 0.7,
    top_p: float = 0.9,
) -> list[str]:
    import torch

    real_b = len(prompts)
    padded_prompts = list(prompts) + [prompts[-1]] * (fixed_batch_size - real_b)
    pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    stop_ids = {tok.eos_token_id}
    for sp in ("<|im_end|>", "<|endoftext|>"):
        sid = tok.convert_tokens_to_ids(sp)
        if isinstance(sid, int) and sid != tok.unk_token_id:
            stop_ids.add(sid)

    raw_ids = [tok.encode(p, add_special_tokens=False) for p in padded_prompts]
    if any(len(ids) > prompt_pad_len for ids in raw_ids):
        max_seen = max(len(ids) for ids in raw_ids)
        raise ValueError(f"Prompt length {max_seen} exceeds prompt_pad_len={prompt_pad_len}")

    real_lens_cpu = [len(ids) for ids in raw_ids]
    left_padded = [[pad_id] * (prompt_pad_len - len(ids)) + ids for ids in raw_ids]

    dev = accel["dev"]
    dtype = accel["dtype"]
    xm = accel["xm"]

    cache.reset()
    input_ids = torch.tensor(left_padded, dtype=torch.long, device=dev)
    real_lens = torch.tensor(real_lens_cpu, dtype=torch.long, device=dev)
    prefill_pos = torch.arange(prompt_pad_len, dtype=torch.long, device=dev)
    mask_4d, pos_ids = _build_4d_prefill_mask(real_lens, prompt_pad_len, cache._max_cache_len, dtype, dev)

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
        next_tok = _sample_next_token(logits[:, -1, :], do_sample=do_sample, temperature=temperature, top_p=top_p)
        if xm is not None:
            xm.mark_step()

        stop_tensor = torch.tensor(sorted(stop_ids), dtype=torch.long, device=dev)
        finished = (next_tok == stop_tensor.view(1, -1)).any(dim=-1)
        gen_chunks = [next_tok]

        check_every = 16
        for step in range(1, max_new_tokens):
            cur_slot = torch.tensor([prompt_pad_len + step - 1], dtype=torch.long, device=dev)
            step_pos = real_lens.unsqueeze(1) + torch.tensor([[step - 1]], dtype=torch.long, device=dev)
            dec_mask = _build_4d_decode_mask(real_lens, cur_slot, prompt_pad_len, cache._max_cache_len, dtype, dev)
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
            next_tok = _sample_next_token(logits_s[:, -1, :], do_sample=do_sample, temperature=temperature, top_p=top_p)
            hit_stop = (next_tok == stop_tensor.view(1, -1)).any(dim=-1)
            finished = finished | hit_stop
            gen_chunks.append(next_tok)

            if (step + 1) % check_every == 0 or step == max_new_tokens - 1:
                if xm is not None:
                    xm.mark_step()
                if bool(finished[:real_b].all().cpu()):
                    break

    all_gen = torch.cat(gen_chunks, dim=1)[:real_b].cpu().tolist()
    texts: list[str] = []
    for seq_ids in all_gen:
        cut = len(seq_ids)
        for i, tid in enumerate(seq_ids):
            if tid in stop_ids:
                cut = i
                break
        texts.append(tok.decode(seq_ids[:cut], skip_special_tokens=True))
    return texts


def eval_model_on_items_tpu(
    model,
    tokenizer,
    items: list[dict[str, Any]],
    out_jsonl: Path,
    accel: dict[str, Any],
    k: int = 5,
    max_new_tokens: int = 256,
    batch_size: int = 16,
    prompt_pad_len: int = 1024,
) -> list[dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if out_jsonl.is_file():
        for ln in out_jsonl.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                r = json.loads(ln)
                done[r["item_id"]] = r

    pending = [it for it in items if it["item_id"] not in done]
    if not pending:
        return [done[it["item_id"]] for it in items]

    cfg = model.config
    head_dim = getattr(cfg, "head_dim", None) or (cfg.hidden_size // cfg.num_attention_heads)
    cache = _FixedBufferCache(
        num_layers=cfg.num_hidden_layers,
        batch_size=batch_size,
        num_kv_heads=cfg.num_key_value_heads,
        max_cache_len=prompt_pad_len + max_new_tokens + 16,
        head_dim=head_dim,
        dtype=accel["dtype"],
        device=accel["dev"],
        mesh=accel["mesh"],
        xs_mod=accel["xs"],
    )

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for start in range(0, len(pending), batch_size):
        chunk = pending[start : start + batch_size]
        prompts = [
            tokenizer.apply_chat_template(
                [
                    {"role": "system", "content": OPENTOM_SYSTEM_PROMPT},
                    {"role": "user", "content": build_opentom_prompt(it)},
                ],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            for it in chunk
        ]
        # 1 greedy pass + (k-1) stochastic passes
        per_item_outputs: list[list[str]] = [[txt] for txt in _static_decode_batch(
            model, tokenizer, prompts, max_new_tokens, accel, cache,
            fixed_batch_size=batch_size, prompt_pad_len=prompt_pad_len, do_sample=False,
        )]
        for _ in range(1, k):
            s_texts = _static_decode_batch(
                model, tokenizer, prompts, max_new_tokens, accel, cache,
                fixed_batch_size=batch_size, prompt_pad_len=prompt_pad_len,
                do_sample=True, temperature=0.7, top_p=0.9,
            )
            for acc_list, txt in zip(per_item_outputs, s_texts):
                acc_list.append(txt)

        with out_jsonl.open("a", encoding="utf-8") as f:
            for it, outs in zip(chunk, per_item_outputs):
                row = score_opentom_from_events(outs, it)
                done[it["item_id"]] = row
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

        el = time.time() - t0
        acc5 = sum(1 for r in done.values() if r["k5_correct"]) / len(done)
        print(f"[{out_jsonl.stem}] {len(done)}/{len(items)} ({el:.0f}s) running k5_acc={acc5:.3f}", flush=True)

    return [done[it["item_id"]] for it in items]


def eval_model_on_items(
    model,
    tokenizer,
    items: list[dict[str, Any]],
    out_jsonl: Path,
    k: int = 5,
    max_new_tokens: int = 256,
) -> list[dict[str, Any]]:
    import torch

    done: dict[str, dict[str, Any]] = {}
    if out_jsonl.is_file():
        for ln in out_jsonl.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                r = json.loads(ln)
                done[r["item_id"]] = r

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for idx, item in enumerate(items, 1):
        if item["item_id"] in done:
            continue
        msgs = [
            {"role": "system", "content": OPENTOM_SYSTEM_PROMPT},
            {"role": "user", "content": build_opentom_prompt(item)},
        ]
        text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        enc = tokenizer(text, return_tensors="pt").to(model.device)
        in_len = enc["input_ids"].shape[1]

        raw_outputs: list[str] = []
        with torch.no_grad():
            # 1 greedy
            g1 = model.generate(
                **enc,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
            raw_outputs.append(tokenizer.decode(g1[0][in_len:], skip_special_tokens=True))
            # k-1 stochastic in one batch
            if k > 1:
                gk = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=True,
                    temperature=0.7,
                    top_p=0.9,
                    num_return_sequences=k - 1,
                    pad_token_id=tokenizer.eos_token_id,
                )
                for seq in gk:
                    raw_outputs.append(tokenizer.decode(seq[in_len:], skip_special_tokens=True))

        row = score_opentom_from_events(raw_outputs, item)
        done[item["item_id"]] = row
        with out_jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

        if idx % 25 == 0 or idx == len(items):
            el = time.time() - t0
            acc5 = sum(1 for r in done.values() if r["k5_correct"]) / len(done)
            print(f"[{out_jsonl.stem}] {idx}/{len(items)} ({el:.0f}s) running k5_acc={acc5:.3f}", flush=True)

    return [done[it["item_id"]] for it in items]


def main() -> None:
    import gc

    p = argparse.ArgumentParser(description="SLSC Phase 4 Zero-Shot OOD OpenToM runner")
    p.add_argument("--opentom", type=Path, required=True)
    p.add_argument("--adapters-root", type=Path, required=True, help="Directory containing dapo_s0 and dapo_s1")
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--model", default="Qwen/Qwen3-8B")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--backend", choices=["auto", "gpu", "tpu"], default="auto")
    p.add_argument("--batch-size", type=int, default=16)
    args = p.parse_args()

    import sys
    import torch
    sys.modules["torchao"] = None  # block incompatible Kaggle torchao 0.10.0 before peft imports it
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    try:
        import peft.import_utils as peft_iu  # type: ignore
        import peft.tuners.lora.torchao as pt_ao  # type: ignore

        peft_iu.is_torchao_available = lambda *a, **kw: False
        pt_ao.is_torchao_available = lambda *a, **kw: False
        pt_ao.dispatch_torchao = lambda *a, **kw: None
    except Exception:
        pass

    use_tpu = args.backend == "tpu" or (args.backend == "auto" and os.environ.get("PJRT_DEVICE") == "TPU")

    items = sample_opentom_binary(args.opentom, seed=42)[: args.limit]
    print(
        f"Loaded OpenToM N={len(items)} stratified items: {Counter(x['stratum'] for x in items)} | backend={'tpu' if use_tpu else 'gpu'}",
        flush=True,
    )

    tok = AutoTokenizer.from_pretrained(args.model)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    all_rows: dict[str, list[dict[str, Any]]] = {}

    if use_tpu:
        accel = _init_tpu_accel()
        for name in ("base", "dapo_s0", "dapo_s1"):
            print(f"[TPU] Loading {name} from {args.model}...", flush=True)
            m = AutoModelForCausalLM.from_pretrained(
                args.model,
                torch_dtype=torch.bfloat16,
                low_cpu_mem_usage=True,
            )
            if name != "base":
                adp_dir = args.adapters_root / name
                print(f"[TPU] Merging LoRA adapter {adp_dir} on CPU...", flush=True)
                m = PeftModel.from_pretrained(m, str(adp_dir)).merge_and_unload()
            m.eval()
            _move_and_shard_qwen(m, accel)
            all_rows[name] = eval_model_on_items_tpu(
                m, tok, items, args.out_dir / f"eval_{name}.jsonl", accel=accel, batch_size=args.batch_size
            )
            del m
            gc.collect()
            if accel["xm"] is not None:
                accel["xm"].mark_step()
        rows_base = all_rows["base"]
    else:
        base_model = AutoModelForCausalLM.from_pretrained(
            args.model,
            torch_dtype=torch.float16,
            device_map="auto",
        )
        base_model.eval()
        rows_base = eval_model_on_items(base_model, tok, items, args.out_dir / "eval_base.jsonl")
        all_rows["base"] = rows_base
        for name in ("dapo_s0", "dapo_s1"):
            adp_dir = args.adapters_root / name
            print(f"Loading adapter {adp_dir}...", flush=True)
            m = PeftModel.from_pretrained(base_model, str(adp_dir))
            m.eval()
            all_rows[name] = eval_model_on_items(m, tok, items, args.out_dir / f"eval_{name}.jsonl")
            base_model = m.unload()

    c_k1_s0 = compare_mcnemar(all_rows["dapo_s0"], rows_base, "k1_correct")
    c_k1_s1 = compare_mcnemar(all_rows["dapo_s1"], rows_base, "k1_correct")
    c_k5_s0 = compare_mcnemar(all_rows["dapo_s0"], rows_base, "k5_correct")
    c_k5_s1 = compare_mcnemar(all_rows["dapo_s1"], rows_base, "k5_correct")

    def _verdict(c0: dict[str, Any], c1: dict[str, Any]) -> str:
        if c0["diff"] > 0 and c1["diff"] > 0 and c0["p"] < 0.05 and c1["p"] < 0.05:
            return "supported"
        if c0["diff"] > 0 and c1["diff"] > 0 and (c0["p"] < 0.05 or c1["p"] < 0.05):
            return "partially_supported"
        return "not_distinguishable"

    summary = {
        "prereg": "slsc/phase4_ood_prereg.md",
        "dataset": "SeacowX/OpenToM (location-fo binary, seed=42)",
        "n_items": len(items),
        "H_P4_a_k1": {"seed0": c_k1_s0, "seed1": c_k1_s1, "reading": _verdict(c_k1_s0, c_k1_s1)},
        "H_P4_a_k5": {"seed0": c_k5_s0, "seed1": c_k5_s1, "reading": _verdict(c_k5_s0, c_k5_s1)},
        "descriptive": {k: summarize_eval(v) for k, v in all_rows.items()},
    }
    (args.out_dir / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
