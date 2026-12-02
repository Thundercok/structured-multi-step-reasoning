"""Gate 7.1 Pilot Runner: SLSC on FANToM v1 (Qwen3-8B-4bit MLX, k=5).

Preregistration: slsc/gate71_prereg.md
Usage:
  .venv/bin/python -m slsc.gate71_pilot --limit 3 --out audit/slsc_gate71_smoke   # quick smoke test
  .venv/bin/python -m slsc.gate71_pilot --limit 30 --out audit/slsc_gate71_20261202
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from slsc.runtime import (
    Event,
    parse_events_json,
    replay_events,
    score_fantom_item,
    slsc_merge_and_replay,
    slsc_merge_v01,
    whole_structure_vote,
)

EXPECTED_FANTOM_SHA = "6a898e95df9fa48608232e45a8eb8f531e4d633aaf1a023a2b910991a6bc7c6e"
DEFAULT_MODEL = str(
    Path(os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface")))
    / "hub"
    / "models--mlx-community--Qwen3-8B-4bit"
    / "snapshots"
    / "545dc4251c05440727734bcd94334791f6ab0192"
)

SYSTEM_PROMPT = (
    "You are a precise state-transition extractor for multi-party conversations.\n"
    "Given a numbered conversation, a list of candidate characters, and a target question,\n"
    "output ONLY valid JSON with two keys:\n"
    '  "present_init": list of character names already present at turn 0,\n'
    '  "events": list of objects {"turn": int, "type": "join"|"leave"|"inform", "agent": str}.\n'
    "Rules:\n"
    "- Use ONLY character names from the provided candidate list.\n"
    "- Emit \"leave\" at the exact turn where a character says goodbye/excuses themselves and exits.\n"
    "- Emit \"join\" at the exact turn where an absent character arrives or returns.\n"
    "- Emit \"inform\" ONLY at the 1 or 2 specific turn(s) that explicitly state the exact key detail/answer\n"
    "  needed for the target question (agent = speaker). Do NOT emit \"inform\" for general chitchat or\n"
    "  later turns that do not explicitly reveal that specific answer.\n"
    "- Output ONLY the compact JSON object, no prose."
)


def load_pilot_items(data_path: Path, limit: int, offset: int = 0) -> list[dict]:
    sha = hashlib.sha256(data_path.read_bytes()).hexdigest()
    assert sha == EXPECTED_FANTOM_SHA, f"FANToM SHA mismatch: {sha}"
    rows = json.loads(data_path.read_text())
    unique_rows: list[dict] = []
    seen_conv: set[int] = set()
    for r in rows:
        cid = r["conv_id"]
        if cid in seen_conv:
            continue
        seen_conv.add(cid)
        unique_rows.append(r)
    return unique_rows[offset : offset + limit]


def format_conversation(item: dict) -> tuple[str, list[str], int]:
    lines = [ln.strip() for ln in item["short_context"].splitlines() if ln.strip()]
    numbered = "\n".join(f"[{i}] {ln}" for i, ln in enumerate(lines))
    qa = item["infoAccessibilityQA_list"]
    agents = sorted(set(qa["correct_answer"]) | set(qa["wrong_answer"]))
    return numbered, agents, len(lines)


def build_prompt(tokenizer, numbered_conv: str, agents: list[str], target_question: str) -> str:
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
        return tokenizer.apply_chat_template(
            msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
    except TypeError:
        return tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)


def _mcnemar_exact(a_ok: list[bool], b_ok: list[bool]) -> dict:
    from math import comb

    only_a = sum(1 for a, b in zip(a_ok, b_ok) if a and not b)
    only_b = sum(1 for a, b in zip(a_ok, b_ok) if b and not a)
    n_disc = only_a + only_b
    if n_disc == 0:
        p = 1.0
    else:
        k = min(only_a, only_b)
        p = min(1.0, 2.0 * sum(comb(n_disc, i) for i in range(k + 1)) / (2 ** n_disc))
    return {"only_a": only_a, "only_b": only_b, "p": round(p, 6)}


def evaluate_records(records: list[dict], items_by_id: dict[str, dict], tau_high: float, tau_low: float) -> dict:
    n = len(records)
    g_flags: list[bool] = []
    ws_flags: list[bool] = []
    v0_flags: list[bool] = []
    v01_flags: list[bool] = []
    g_bin_ok = ws_bin_ok = v0_bin_ok = v01_bin_ok = bin_tot = 0

    all_by_label_v0: dict[str, list[bool]] = {"verified": [], "low": []}
    bin_by_label_v0: dict[str, list[bool]] = {"verified": [], "low": []}
    all_by_label_v01: dict[str, list[bool]] = {"verified": [], "low": []}
    bin_by_label_v01: dict[str, list[bool]] = {"verified": [], "low": []}
    parse_valid_samples = 0
    parse_total_samples = 0

    for rec in records:
        item = items_by_id[rec["set_id"]]
        agents = rec["agents"]
        max_turn = rec["n_turns"]
        valid_set = set(agents)

        greedy_evs = parse_events_json(rec["greedy_raw"], valid_set, max_turn)
        sample_evs: list[list[Event]] = []
        for raw in rec["sample_raws"]:
            evs = parse_events_json(raw, valid_set, max_turn)
            parse_total_samples += 1
            if evs:
                parse_valid_samples += 1
            sample_evs.append(evs)

        g_res = replay_events(greedy_evs, agents)
        ws_knowers, _ = whole_structure_vote(sample_evs, agents)
        v0_res = slsc_merge_and_replay(sample_evs, agents, tau_high=tau_high, tau_low=tau_low)
        v01_res = slsc_merge_v01(sample_evs, agents, n_turns=max_turn, tau_pt=0.6, tau_inf=0.6, tau_high=tau_high)

        g_sc = score_fantom_item(item, g_res.knowers)
        ws_sc = score_fantom_item(item, ws_knowers)
        v0_sc = score_fantom_item(item, v0_res.knowers)
        v01_sc = score_fantom_item(item, v01_res.knowers)

        g_flags.append(g_sc["all_ok"])
        ws_flags.append(ws_sc["all_ok"])
        v0_flags.append(v0_sc["all_ok"])
        v01_flags.append(v01_sc["all_ok"])

        g_bin_ok += g_sc["binary_correct"]
        ws_bin_ok += ws_sc["binary_correct"]
        v0_bin_ok += v0_sc["binary_correct"]
        v01_bin_ok += v01_sc["binary_correct"]
        bin_tot += v0_sc["binary_total"]

        all_by_label_v0["verified" if v0_res.overall_label == "verified" else "low"].append(v0_sc["all_ok"])
        all_by_label_v01["verified" if v01_res.overall_label == "verified" else "low"].append(v01_sc["all_ok"])

        for agent, ok in v0_sc["binary_per_agent"]:
            alb = v0_res.agent_labels.get(agent, "hypothesis")
            bin_by_label_v0["verified" if alb == "verified" else "low"].append(ok)
        for agent, ok in v01_sc["binary_per_agent"]:
            alb = v01_res.agent_labels.get(agent, "hypothesis")
            bin_by_label_v01["verified" if alb == "verified" else "low"].append(ok)

    def _err_rate(oks: list[bool]) -> float | None:
        return round(1.0 - sum(oks) / len(oks), 4) if oks else None

    def _calib(all_d: dict[str, list[bool]], bin_d: dict[str, list[bool]]) -> dict:
        eav, eal = _err_rate(all_d["verified"]), _err_rate(all_d["low"])
        ebv, ebl = _err_rate(bin_d["verified"]), _err_rate(bin_d["low"])
        return {
            "all_verified_n": len(all_d["verified"]),
            "all_verified_err": eav,
            "all_low_n": len(all_d["low"]),
            "all_low_err": eal,
            "all_err_gap": round(eal - eav, 4) if (eal is not None and eav is not None) else None,
            "bin_verified_n": len(bin_d["verified"]),
            "bin_verified_err": ebv,
            "bin_low_n": len(bin_d["low"]),
            "bin_low_err": ebl,
            "bin_err_gap": round(ebl - ebv, 4) if (ebl is not None and ebv is not None) else None,
        }

    g_all, ws_all, v0_all, v01_all = sum(g_flags), sum(ws_flags), sum(v0_flags), sum(v01_flags)
    return {
        "n_conversations": n,
        "k_samples": len(records[0]["sample_raws"]) if records else 0,
        "parse_nonempty_rate": round(parse_valid_samples / max(1, parse_total_samples), 4),
        "All_accuracy": {
            "single_greedy": {"correct": g_all, "total": n, "rate": round(g_all / max(1, n), 4)},
            "whole_structure_vote": {"correct": ws_all, "total": n, "rate": round(ws_all / max(1, n), 4)},
            "slsc_v0": {"correct": v0_all, "total": n, "rate": round(v0_all / max(1, n), 4)},
            "slsc_v01": {"correct": v01_all, "total": n, "rate": round(v01_all / max(1, n), 4)},
        },
        "binary_accuracy": {
            "single_greedy": {"correct": g_bin_ok, "total": bin_tot, "rate": round(g_bin_ok / max(1, bin_tot), 4)},
            "whole_structure_vote": {"correct": ws_bin_ok, "total": bin_tot, "rate": round(ws_bin_ok / max(1, bin_tot), 4)},
            "slsc_v0": {"correct": v0_bin_ok, "total": bin_tot, "rate": round(v0_bin_ok / max(1, bin_tot), 4)},
            "slsc_v01": {"correct": v01_bin_ok, "total": bin_tot, "rate": round(v01_bin_ok / max(1, bin_tot), 4)},
        },
        "mcnemar_All": {
            "slsc_v01_vs_single_greedy": _mcnemar_exact(v01_flags, g_flags),
            "slsc_v01_vs_whole_structure": _mcnemar_exact(v01_flags, ws_flags),
            "slsc_v0_vs_single_greedy": _mcnemar_exact(v0_flags, g_flags),
            "slsc_v0_vs_whole_structure": _mcnemar_exact(v0_flags, ws_flags),
        },
        "calibration_v0": _calib(all_by_label_v0, bin_by_label_v0),
        "calibration_v01": _calib(all_by_label_v01, bin_by_label_v01),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data/fantom/fantom_v1.json"))
    p.add_argument("--model", type=str, default=DEFAULT_MODEL)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--temp", type=float, default=0.7)
    p.add_argument("--max-tokens", type=int, default=256)
    p.add_argument("--tau-high", type=float, default=0.8)
    p.add_argument("--tau-low", type=float, default=0.4)
    p.add_argument("--out", type=Path, default=Path("audit/slsc_gate71_20261202"))
    args = p.parse_args()

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    args.out.mkdir(parents=True, exist_ok=True)
    parses_path = args.out / "parses.jsonl"

    items = load_pilot_items(args.data, args.limit, offset=args.offset)
    items_by_id = {it["set_id"]: it for it in items}

    done: dict[str, dict] = {}
    if parses_path.exists():
        for ln in parses_path.read_text().splitlines():
            if ln.strip():
                r = json.loads(ln)
                done[r["set_id"]] = r

    todo = [it for it in items if it["set_id"] not in done]
    if todo:
        import mlx.core as mx
        from mlx_lm import generate, load
        from mlx_lm.sample_utils import make_sampler

        model, tok = load(args.model)
        greedy_sampler = make_sampler(temp=0.0)
        sample_sampler = make_sampler(temp=args.temp, top_p=0.9)

        with parses_path.open("a") as fout:
            for idx, it in enumerate(todo, 1):
                t0 = time.perf_counter()
                numbered, agents, n_turns = format_conversation(it)
                prompt = build_prompt(tok, numbered, agents, it["factQA"]["question"])
                mx.random.seed(0)
                greedy_raw = generate(model, tok, prompt=prompt, max_tokens=args.max_tokens, sampler=greedy_sampler, verbose=False)
                sample_raws = []
                for s in range(args.k):
                    mx.random.seed(100 + s)
                    raw = generate(model, tok, prompt=prompt, max_tokens=args.max_tokens, sampler=sample_sampler, verbose=False)
                    sample_raws.append(raw)
                dt = round(time.perf_counter() - t0, 2)
                rec = {
                    "set_id": it["set_id"],
                    "conv_id": it["conv_id"],
                    "agents": agents,
                    "n_turns": n_turns,
                    "greedy_raw": greedy_raw,
                    "sample_raws": sample_raws,
                    "seconds": dt,
                }
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fout.flush()
                done[it["set_id"]] = rec
                print(f"[{len(done)}/{len(items)}] {it['set_id']} done in {dt}s", flush=True)

    ordered_records = [done[it["set_id"]] for it in items]
    summary = evaluate_records(ordered_records, items_by_id, tau_high=args.tau_high, tau_low=args.tau_low)
    (args.out / "results.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
