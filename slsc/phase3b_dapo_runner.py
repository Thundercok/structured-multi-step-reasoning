"""Kaggle 2xT4 runner for Phase 3b SLSC-DAPO (Dynamic-Filtering GRPO, Qwen/Qwen3-8B fp16).

Subcommands:
  train   --run DIR --seed S --model MODEL
  eval    --run DIR --tag TAG [--adapter DIR] --model MODEL
  analyze --run DIR
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from slsc.gate71_pilot import format_conversation
from slsc.phase2_kaggle_runner import (
    DEFAULT_MODEL,
    LORA_ALPHA,
    LORA_RANK,
    MAX_SEQ_LEN,
    NUM_LORA_LAYERS,
    TARGET_MODULES,
    _batched_generate,
    _holm_reading,
    _mcnemar_exact,
    _patch_peft_optional_backends,
    _score_tag,
    build_chat_prompt,
    cmd_eval,
    read_jsonl,
)
from slsc.phase3_grpo_runner import _completion_logprobs, verifier_reward

DAPO_LR = 2e-5
TARGET_UPDATES = 80
MAX_ROLLOUTS = 240
GROUP_SIZE = 6
KL_BETA = 0.04
GEN_TEMP = 1.0
GEN_MAX_NEW = 220


def cmd_train_dapo(run_dir: Path, seed: int, model_id: str) -> Path:
    import torch

    _patch_peft_optional_backends()
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    dst = run_dir / "adapters" / f"dapo_s{seed}"
    if (dst / "adapter_model.safetensors").exists():
        print(f"Skip {dst}: already exists", flush=True)
        return dst

    train_items = read_jsonl(run_dir / "data" / "train_441.jsonl")
    assert len(train_items) > 0
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

    tok = AutoTokenizer.from_pretrained(model_id)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    tok.padding_side = "left"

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

    trainable = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.Adam(trainable, lr=DAPO_LR)
    rng = random.Random(seed)
    order = list(range(len(train_items)))
    rng.shuffle(order)

    first_dev = next(model.parameters()).device
    eos_id = tok.eos_token_id
    stats_rewards: list[float] = []
    stats_all: list[float] = []
    stats_kl: list[float] = []
    actual_updates = 0
    skipped_zero_var = 0
    total_rollouts = 0
    t_start = time.perf_counter()

    for rollout_idx in range(MAX_ROLLOUTS):
        if actual_updates >= TARGET_UPDATES:
            break
        total_rollouts += 1
        it = train_items[order[rollout_idx % len(order)]]
        numbered, agents, n_turns = format_conversation(it)
        prompt_str = build_chat_prompt(tok, numbered, agents, it["factQA"]["question"])

        # 1. Diverse on-policy group rollout (G=6 as two 3-sample micro-batches to avoid T4 OOM)
        model.eval()
        comps = []
        for mb in range(2):
            mb_size = GROUP_SIZE // 2
            torch.manual_seed(2000 * seed + rollout_idx * 2 + mb)
            torch.cuda.manual_seed_all(2000 * seed + rollout_idx * 2 + mb)
            comps.extend(
                _batched_generate(
                    model, tok, [prompt_str] * mb_size, max_new_tokens=GEN_MAX_NEW, do_sample=True, temp=GEN_TEMP
                )
            )

        # 2. Deterministic verifier scoring + DAPO dynamic filter
        rewards = []
        alls = []
        for c in comps:
            r, ok, _ = verifier_reward(c, it, agents, n_turns)
            rewards.append(r)
            alls.append(1.0 if ok else 0.0)
        mean_r = sum(rewards) / GROUP_SIZE
        std_r = (sum((x - mean_r) ** 2 for x in rewards) / GROUP_SIZE) ** 0.5
        stats_rewards.append(mean_r)
        stats_all.append(sum(alls) / GROUP_SIZE)

        if std_r < 1e-6:
            skipped_zero_var += 1
            if total_rollouts % 25 == 0:
                print(
                    f"[dapo_s{seed}] rollouts={total_rollouts}/{MAX_ROLLOUTS} updates={actual_updates}/{TARGET_UPDATES} "
                    f"skipped={skipped_zero_var} mean_All={sum(stats_all[-25:])/len(stats_all[-25:]):.3f} ({round(time.perf_counter()-t_start,1)}s)",
                    flush=True,
                )
            continue

        advs = [(r - mean_r) / (std_r + 1e-4) for r in rewards]

        # 3. GRPO policy gradient + Schulman KL vs frozen base
        model.train()
        opt.zero_grad(set_to_none=True)
        p_ids = tok.encode(prompt_str, add_special_tokens=False)
        valid_updates = 0
        step_kls: list[float] = []

        for c, adv in zip(comps, advs):
            c_ids = tok.encode(c, add_special_tokens=False)
            if eos_id is not None and (not c_ids or c_ids[-1] != eos_id):
                c_ids = [*c_ids, eos_id]
            full_ids_list = (p_ids + c_ids)[:MAX_SEQ_LEN]
            p_len = min(len(p_ids), len(full_ids_list))
            if len(full_ids_list) <= p_len or p_len == 0:
                continue
            full_t = torch.tensor([full_ids_list], dtype=torch.long, device=first_dev)

            with torch.no_grad():
                with model.disable_adapter():
                    ref_lp = _completion_logprobs(model, full_t, p_len)

            pol_lp = _completion_logprobs(model, full_t, p_len)
            log_ratio = (ref_lp.to(pol_lp.device) - pol_lp).clamp(-10.0, 10.0)
            kl = torch.exp(log_ratio) - log_ratio - 1.0
            step_kls.append(float(kl.mean().detach().cpu()))
            loss_j = -(adv * pol_lp - KL_BETA * kl).mean() / GROUP_SIZE
            loss_j.backward()
            valid_updates += 1

        if valid_updates > 0:
            torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            opt.step()
            actual_updates += 1
            if step_kls:
                stats_kl.append(sum(step_kls) / len(step_kls))
        opt.zero_grad(set_to_none=True)

        if actual_updates % 10 == 0 or actual_updates == TARGET_UPDATES:
            tail_r = stats_rewards[-20:]
            tail_a = stats_all[-20:]
            tail_kl = stats_kl[-10:] if stats_kl else [0.0]
            print(
                f"[dapo_s{seed}] updates={actual_updates}/{TARGET_UPDATES} rollouts={total_rollouts} "
                f"skipped={skipped_zero_var} mean_R={sum(tail_r)/len(tail_r):.3f} "
                f"mean_All={sum(tail_a)/len(tail_a):.3f} mean_KL={sum(tail_kl)/len(tail_kl):.4f} ({round(time.perf_counter()-t_start,1)}s)",
                flush=True,
            )

    dst.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(dst))
    (dst / "train_meta.json").write_text(json.dumps({
        "model": model_id,
        "seed": seed,
        "n_train": len(train_items),
        "target_updates": TARGET_UPDATES,
        "actual_updates": actual_updates,
        "total_rollouts": total_rollouts,
        "skipped_zero_var": skipped_zero_var,
        "zero_var_rate": round(skipped_zero_var / max(1, total_rollouts), 4),
        "group_size": GROUP_SIZE,
        "gen_temp": GEN_TEMP,
        "lr": DAPO_LR,
        "kl_beta": KL_BETA,
        "final_20_mean_reward": round(sum(stats_rewards[-20:]) / max(1, len(stats_rewards[-20:])), 4),
        "final_20_mean_all": round(sum(stats_all[-20:]) / max(1, len(stats_all[-20:])), 4),
        "final_10_mean_kl": round(sum(stats_kl[-10:]) / max(1, len(stats_kl[-10:])), 5) if stats_kl else 0.0,
    }, indent=2) + "\n")
    return dst


def cmd_analyze_dapo(run_dir: Path) -> dict:
    test_items = read_jsonl(run_dir / "data" / "test_123.jsonl")
    items_by_id = {it["set_id"]: it for it in test_items}
    order = [it["set_id"] for it in test_items]

    turns_by_id = {}
    for it in test_items:
        _, _, n_turns = format_conversation(it)
        turns_by_id[it["set_id"]] = n_turns
    med_turns = statistics.median(turns_by_id.values())

    scored: dict[str, dict] = {}
    for tag in ("base", "dapo_s0", "dapo_s1"):
        p = run_dir / f"eval_{tag}" / "parses.jsonl"
        by_id = {r["set_id"]: r for r in read_jsonl(p)}
        recs = [by_id[sid] for sid in order]
        sc = _score_tag(recs, items_by_id)
        short_k1 = [ok for sid, ok in zip(order, sc["_k1_flags"]) if turns_by_id[sid] <= med_turns]
        long_k1 = [ok for sid, ok in zip(order, sc["_k1_flags"]) if turns_by_id[sid] > med_turns]
        short_k5 = [ok for sid, ok in zip(order, sc["_k5_flags"]) if turns_by_id[sid] <= med_turns]
        long_k5 = [ok for sid, ok in zip(order, sc["_k5_flags"]) if turns_by_id[sid] > med_turns]
        sc["length_split_All"] = {
            "median_turns": med_turns,
            "short_n": len(short_k1),
            "short_k1_rate": round(sum(short_k1) / max(1, len(short_k1)), 4),
            "short_k5_rate": round(sum(short_k5) / max(1, len(short_k5)), 4),
            "long_n": len(long_k1),
            "long_k1_rate": round(sum(long_k1) / max(1, len(long_k1)), 4),
            "long_k5_rate": round(sum(long_k5) / max(1, len(long_k5)), 4),
        }
        meta_p = run_dir / "adapters" / tag / "train_meta.json"
        if meta_p.exists():
            sc["train_meta"] = json.loads(meta_p.read_text())
        scored[tag] = sc

    h_a_s0 = _mcnemar_exact(scored["dapo_s0"]["_k1_flags"], scored["base"]["_k1_flags"])
    h_a_s1 = _mcnemar_exact(scored["dapo_s1"]["_k1_flags"], scored["base"]["_k1_flags"])
    h_b_s0 = _mcnemar_exact(scored["dapo_s0"]["_k1_flags"], scored["base"]["_k5_flags"])
    h_b_s1 = _mcnemar_exact(scored["dapo_s1"]["_k1_flags"], scored["base"]["_k5_flags"])
    h_c_s0 = _mcnemar_exact(scored["dapo_s0"]["_k5_flags"], scored["base"]["_k5_flags"])
    h_c_s1 = _mcnemar_exact(scored["dapo_s1"]["_k5_flags"], scored["base"]["_k5_flags"])

    clean_desc = {
        tag: {k: v for k, v in d.items() if not k.startswith("_")}
        for tag, d in scored.items()
    }
    report = {
        "prereg": "slsc/phase3b_dapo_prereg.md",
        "n_sealed_test": len(test_items),
        "H_P3b_a_dapo_k1_vs_base_k1": {
            "seed0": h_a_s0,
            "seed1": h_a_s1,
            "reading": _holm_reading(h_a_s0, h_a_s1),
        },
        "H_P3b_b_dapo_k1_vs_base_k5": {
            "seed0": h_b_s0,
            "seed1": h_b_s1,
            "reading": _holm_reading(h_b_s0, h_b_s1),
        },
        "H_P3b_c_dapo_k5_vs_base_k5": {
            "seed0": h_c_s0,
            "seed1": h_c_s1,
            "reading": _holm_reading(h_c_s0, h_c_s1),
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
        cmd_train_dapo(args.run, args.seed, args.model)
    elif args.cmd == "eval":
        cmd_eval(args.run, args.tag, args.model, args.adapter, args.k)
    elif args.cmd == "analyze":
        cmd_analyze_dapo(args.run)


if __name__ == "__main__":
    main()
