"""Kaggle 2xT4 runner for Phase 2 SLSC-STaR (Qwen/Qwen3-8B fp16).

Subcommands:
  train   --run DIR --seed S --model MODEL
  eval    --run DIR --tag TAG [--adapter DIR] --model MODEL
  analyze --run DIR
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

from slsc.gate71_pilot import SYSTEM_PROMPT, format_conversation
from slsc.runtime import (
    Event,
    parse_events_json,
    replay_events,
    score_fantom_item,
    slsc_merge_v01,
    whole_structure_vote,
)

DEFAULT_MODEL = "Qwen/Qwen3-8B"
NUM_LORA_LAYERS = 8
LORA_RANK = 8
LORA_ALPHA = 160
LR = 5e-5
ITERS = 144  # 2 epochs over 72 verified conversations
MAX_SEQ_LEN = 1280
BATCH_SIZE_EVAL = 8
TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def _patch_peft_optional_backends() -> None:
    try:
        import peft.tuners.lora.torchao as pt_ao  # type: ignore

        pt_ao.dispatch_torchao = lambda *a, **kw: None
    except Exception:
        pass


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def build_chat_prompt(tok, numbered_conv: str, agents: list[str], target_question: str) -> str:
    user_msg = (
        f"Candidate characters: {', '.join(agents)}\n"
        f"Target information question: {target_question}\n\n"
        f"Conversation:\n{numbered_conv}\n\n"
        "Return ONLY the JSON object."
    )
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    try:
        return tok.apply_chat_template(
            msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
    except TypeError:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def cmd_train(run_dir: Path, seed: int, model_id: str) -> Path:
    import torch

    _patch_peft_optional_backends()
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    dst = run_dir / "adapters" / f"star_s{seed}"
    if (dst / "adapter_model.safetensors").exists():
        print(f"Skip {dst}: already exists", flush=True)
        return dst

    rows = read_jsonl(run_dir / "data" / "train.jsonl")
    assert len(rows) > 0
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

    tok = AutoTokenizer.from_pretrained(model_id)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token

    base = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=torch.float16, device_map="auto"
    )
    n_layers = base.config.num_hidden_layers
    layers = list(range(n_layers - NUM_LORA_LAYERS, n_layers))
    cfg = LoraConfig(
        r=LORA_RANK,
        lora_alpha=LORA_ALPHA,
        lora_dropout=0.0,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=TARGET_MODULES,
        layers_to_transform=layers,
    )
    model = get_peft_model(base, cfg)
    for p in model.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    model.train()

    opt = torch.optim.Adam([p for p in model.parameters() if p.requires_grad], lr=LR)
    rng = random.Random(seed)
    order: list[int] = []
    while len(order) < ITERS:
        ep = list(range(len(rows)))
        rng.shuffle(ep)
        order.extend(ep)
    order = order[:ITERS]

    first_dev = next(model.parameters()).device
    losses: list[float] = []
    eos = tok.eos_token or "<|im_end|>"

    for step_idx, row_idx in enumerate(order):
        row = rows[row_idx]
        prompt_str = build_chat_prompt(tok, row["numbered_conv"], row["agents"], row["target_question"])
        target_str = row["target_json"] + eos
        p_ids = tok.encode(prompt_str, add_special_tokens=False)
        t_ids = tok.encode(target_str, add_special_tokens=False)
        full_ids = (p_ids + t_ids)[:MAX_SEQ_LEN]
        prompt_len = min(len(p_ids), len(full_ids))
        if len(full_ids) <= prompt_len:
            continue

        inp = torch.tensor([full_ids], dtype=torch.long, device=first_dev)
        labels = torch.full_like(inp, -100)
        labels[:, prompt_len:] = inp[:, prompt_len:]

        opt.zero_grad(set_to_none=True)
        out = model(input_ids=inp, use_cache=False)
        shift_logits = out.logits[:, :-1, :].float().contiguous()
        shift_labels = labels[:, 1:].to(shift_logits.device).contiguous()
        loss = torch.nn.functional.cross_entropy(
            shift_logits.view(-1, shift_logits.size(-1)),
            shift_labels.view(-1),
            ignore_index=-100,
        )
        loss.backward()
        opt.step()
        losses.append(float(loss.detach().cpu()))
        if (step_idx + 1) % 24 == 0 or (step_idx + 1) == ITERS:
            tail = losses[-24:]
            print(f"[star_s{seed}] step {step_idx+1}/{ITERS} mean_loss={sum(tail)/len(tail):.4f}", flush=True)

    dst.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(dst))
    (dst / "train_meta.json").write_text(json.dumps({
        "model": model_id,
        "seed": seed,
        "n_train": len(rows),
        "iters": ITERS,
        "lr": LR,
        "lora_r": LORA_RANK,
        "lora_alpha": LORA_ALPHA,
        "layers_transformed": layers,
        "final_24_loss": round(sum(losses[-24:]) / max(1, len(losses[-24:])), 5),
    }, indent=2) + "\n")
    return dst


def _batched_generate(model, tok, prompts: list[str], max_new_tokens: int, do_sample: bool, temp: float = 0.7) -> list[str]:
    import torch

    tok.padding_side = "left"
    enc = tok(prompts, return_tensors="pt", padding=True, add_special_tokens=False)
    first_dev = next(model.parameters()).device
    enc = {k: v.to(first_dev) for k, v in enc.items()}
    in_len = enc["input_ids"].shape[1]
    gen_kwargs = {
        "max_new_tokens": max_new_tokens,
        "do_sample": do_sample,
        "pad_token_id": tok.pad_token_id,
        "eos_token_id": tok.eos_token_id,
    }
    if do_sample:
        gen_kwargs["temperature"] = temp
        gen_kwargs["top_p"] = 0.9
    else:
        gen_kwargs["temperature"] = None
        gen_kwargs["top_p"] = None
        gen_kwargs["top_k"] = None
    with torch.no_grad():
        out = model.generate(**enc, **gen_kwargs)
    return [tok.decode(out[i, in_len:], skip_special_tokens=True) for i in range(len(prompts))]


def cmd_eval(run_dir: Path, tag: str, model_id: str, adapter_dir: str | None = None, k: int = 5, temp: float = 0.7) -> Path:
    import torch

    _patch_peft_optional_backends()
    from transformers import AutoModelForCausalLM, AutoTokenizer

    out_dir = run_dir / f"eval_{tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    parses_path = out_dir / "parses.jsonl"

    test_items = read_jsonl(run_dir / "data" / "test_123.jsonl")
    done: dict[str, dict] = {}
    if parses_path.exists():
        for r in read_jsonl(parses_path):
            done[r["set_id"]] = r

    todo = [it for it in test_items if it["set_id"] not in done]
    if not todo:
        print(f"Skip eval_{tag}: all {len(test_items)} items already done", flush=True)
        return parses_path

    tok = AutoTokenizer.from_pretrained(model_id)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    tok.padding_side = "left"

    base = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=torch.float16, device_map="auto"
    )
    if adapter_dir:
        from peft import PeftModel

        model = PeftModel.from_pretrained(base, adapter_dir)
        model = model.merge_and_unload()
    else:
        model = base
    model.eval()

    t_start = time.perf_counter()
    with parses_path.open("a") as fout:
        for i in range(0, len(todo), BATCH_SIZE_EVAL):
            batch = todo[i : i + BATCH_SIZE_EVAL]
            prompts = []
            metas = []
            for it in batch:
                numbered, agents, n_turns = format_conversation(it)
                prompts.append(build_chat_prompt(tok, numbered, agents, it["factQA"]["question"]))
                metas.append((it["set_id"], it["conv_id"], agents, n_turns))

            t0 = time.perf_counter()
            torch.manual_seed(0)
            greedy_outs = _batched_generate(model, tok, prompts, max_new_tokens=256, do_sample=False)
            sample_lists: list[list[str]] = [[] for _ in batch]
            for s in range(k):
                torch.manual_seed(100 + s)
                torch.cuda.manual_seed_all(100 + s)
                s_outs = _batched_generate(model, tok, prompts, max_new_tokens=256, do_sample=True, temp=temp)
                for j, txt in enumerate(s_outs):
                    sample_lists[j].append(txt)
            dt = round(time.perf_counter() - t0, 2)

            for (sid, cid, agents, n_turns), g_raw, s_raws in zip(metas, greedy_outs, sample_lists):
                rec = {
                    "set_id": sid,
                    "conv_id": cid,
                    "agents": agents,
                    "n_turns": n_turns,
                    "greedy_raw": g_raw,
                    "sample_raws": s_raws,
                }
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                done[sid] = rec
            fout.flush()
            print(f"[eval_{tag}] {len(done)}/{len(test_items)} done (batch {dt}s, total {round(time.perf_counter()-t_start,1)}s)", flush=True)

    return parses_path


def _mcnemar_exact(a_ok: list[bool], b_ok: list[bool]) -> dict:
    n = len(a_ok)
    only_a = sum(1 for a, b in zip(a_ok, b_ok) if a and not b)
    only_b = sum(1 for a, b in zip(a_ok, b_ok) if b and not a)
    n_disc = only_a + only_b
    if n_disc == 0:
        p = 1.0
    else:
        k = min(only_a, only_b)
        p = min(1.0, 2.0 * sum(math.comb(n_disc, i) for i in range(k + 1)) / (2 ** n_disc))
    diff = (sum(a_ok) - sum(b_ok)) / max(1, n)
    return {
        "n": n,
        "a": sum(a_ok),
        "b": sum(b_ok),
        "only_a": only_a,
        "only_b": only_b,
        "diff": round(diff, 4),
        "p": round(p, 6),
    }


def _holm_reading(s0: dict, s1: dict) -> str:
    pairs = sorted([(s0["p"], s0["diff"]), (s1["p"], s1["diff"])], key=lambda x: x[0])
    # Check if any seed is statistically significant in opposite direction
    if (pairs[0][0] < 0.025 and pairs[0][1] < 0) or (pairs[1][0] < 0.05 and pairs[1][1] < 0):
        return "opposite_or_inconsistent"
    if pairs[0][0] >= 0.025:
        return "not_distinguishable"
    if pairs[1][0] < 0.05 and pairs[1][1] > 0:
        return "supported_both_seeds"
    if pairs[1][1] > 0:
        return "supported_one_seed_same_dir"
    return "mixed_one_seed_opposite_ns"


def _score_tag(records: list[dict], items_by_id: dict[str, dict]) -> dict:
    k1_flags: list[bool] = []
    k5_flags: list[bool] = []
    k1_bin_ok = k5_bin_ok = bin_tot = 0
    ver_ok = ver_n = low_ok = low_n = 0
    parse_ok = parse_tot = 0

    for rec in records:
        it = items_by_id[rec["set_id"]]
        agents = rec["agents"]
        vset = set(agents)
        max_turn = rec["n_turns"]

        g_evs = parse_events_json(rec["greedy_raw"], vset, max_turn)
        s_evs: list[list[Event]] = []
        for raw in rec["sample_raws"]:
            evs = parse_events_json(raw, vset, max_turn)
            parse_tot += 1
            if evs:
                parse_ok += 1
            s_evs.append(evs)

        g_res = replay_events(g_evs, agents)
        ws_k, _ = whole_structure_vote(s_evs, agents)
        v01_res = slsc_merge_v01(s_evs, agents, n_turns=max_turn, tau_pt=0.6, tau_inf=0.6, tau_high=0.8)

        g_sc = score_fantom_item(it, g_res.knowers)
        ws_sc = score_fantom_item(it, ws_k)

        k1_flags.append(g_sc["all_ok"])
        k5_flags.append(ws_sc["all_ok"])
        k1_bin_ok += g_sc["binary_correct"]
        k5_bin_ok += ws_sc["binary_correct"]
        bin_tot += ws_sc["binary_total"]

        for ag, ok in ws_sc["binary_per_agent"]:
            if v01_res.agent_labels.get(ag) == "verified":
                ver_n += 1
                ver_ok += int(ok)
            else:
                low_n += 1
                low_ok += int(ok)

    n = len(records)
    ver_err = round(1.0 - ver_ok / ver_n, 4) if ver_n else None
    low_err = round(1.0 - low_ok / low_n, 4) if low_n else None
    return {
        "n": n,
        "parse_nonempty_rate": round(parse_ok / max(1, parse_tot), 4),
        "k1_All": {"correct": sum(k1_flags), "total": n, "rate": round(sum(k1_flags) / max(1, n), 4)},
        "k5_All": {"correct": sum(k5_flags), "total": n, "rate": round(sum(k5_flags) / max(1, n), 4)},
        "k1_binary": {"correct": k1_bin_ok, "total": bin_tot, "rate": round(k1_bin_ok / max(1, bin_tot), 4)},
        "k5_binary": {"correct": k5_bin_ok, "total": bin_tot, "rate": round(k5_bin_ok / max(1, bin_tot), 4)},
        "calibration_k5_binary": {
            "verified_n": ver_n,
            "verified_err": ver_err,
            "low_n": low_n,
            "low_err": low_err,
            "err_gap_low_minus_verified": round(low_err - ver_err, 4) if (low_err is not None and ver_err is not None) else None,
        },
        "_k1_flags": k1_flags,
        "_k5_flags": k5_flags,
    }


def cmd_analyze(run_dir: Path) -> dict:
    test_items = read_jsonl(run_dir / "data" / "test_123.jsonl")
    items_by_id = {it["set_id"]: it for it in test_items}
    order = [it["set_id"] for it in test_items]

    scored: dict[str, dict] = {}
    for tag in ("base", "star_s0", "star_s1"):
        p = run_dir / f"eval_{tag}" / "parses.jsonl"
        by_id = {r["set_id"]: r for r in read_jsonl(p)}
        recs = [by_id[sid] for sid in order]
        scored[tag] = _score_tag(recs, items_by_id)

    h_p2a_s0 = _mcnemar_exact(scored["star_s0"]["_k1_flags"], scored["base"]["_k1_flags"])
    h_p2a_s1 = _mcnemar_exact(scored["star_s1"]["_k1_flags"], scored["base"]["_k1_flags"])
    h_p2b_s0 = _mcnemar_exact(scored["star_s0"]["_k1_flags"], scored["base"]["_k5_flags"])
    h_p2b_s1 = _mcnemar_exact(scored["star_s1"]["_k1_flags"], scored["base"]["_k5_flags"])
    h_p2c_s0 = _mcnemar_exact(scored["star_s0"]["_k5_flags"], scored["base"]["_k5_flags"])
    h_p2c_s1 = _mcnemar_exact(scored["star_s1"]["_k5_flags"], scored["base"]["_k5_flags"])

    clean_desc = {
        tag: {k: v for k, v in d.items() if not k.startswith("_")}
        for tag, d in scored.items()
    }
    report = {
        "prereg": "slsc/phase2_star_prereg.md",
        "n_sealed_test": len(test_items),
        "H_P2a_star_k1_vs_base_k1": {
            "seed0": h_p2a_s0,
            "seed1": h_p2a_s1,
            "reading": _holm_reading(h_p2a_s0, h_p2a_s1),
        },
        "H_P2b_star_k1_vs_base_k5": {
            "seed0": h_p2b_s0,
            "seed1": h_p2b_s1,
            "reading": _holm_reading(h_p2b_s0, h_p2b_s1),
        },
        "H_P2c_star_k5_vs_base_k5": {
            "seed0": h_p2c_s0,
            "seed1": h_p2c_s1,
            "reading": _holm_reading(h_p2c_s0, h_p2c_s1),
        },
        "descriptive": clean_desc,
    }
    (run_dir / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    p_tr = sub.add_parser("train")
    p_tr.add_argument("--run", type=Path, required=True)
    p_tr.add_argument("--seed", type=int, required=True)
    p_tr.add_argument("--model", type=str, default=DEFAULT_MODEL)

    p_ev = sub.add_parser("eval")
    p_ev.add_argument("--run", type=Path, required=True)
    p_ev.add_argument("--tag", type=str, required=True)
    p_ev.add_argument("--adapter", type=str, default=None)
    p_ev.add_argument("--model", type=str, default=DEFAULT_MODEL)
    p_ev.add_argument("--k", type=int, default=5)

    p_an = sub.add_parser("analyze")
    p_an.add_argument("--run", type=Path, required=True)

    args = p.parse_args()
    if args.cmd == "train":
        cmd_train(args.run, args.seed, args.model)
    elif args.cmd == "eval":
        cmd_eval(args.run, args.tag, args.model, args.adapter, args.k)
    elif args.cmd == "analyze":
        cmd_analyze(args.run)


if __name__ == "__main__":
    main()
