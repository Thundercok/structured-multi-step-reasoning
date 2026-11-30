"""Compute the EACL paper numbers that no committed script produced.

All three are post-hoc. The definitions were chosen on 2026-12-01 *after* seeing the paper's
numbers, by trying the plausible readings and keeping the one that reproduces them. That is
reverse engineering, not a pre-registered analysis, and `out/unsourced.json` says so.

1. Table 2, "Post-hoc: originally_correct (B1)": adapter-level OLS (the same
   `adapter_level_test` as the primary H4 row) on B1 interventions whose question the
   adapter answered correctly before the edit.
2. "Originally-correct" paired 0% vs 100% per seed: exact McNemar (`paired` from the sealed
   test module) on questions that are B1 *and* originally correct in *both* adapters.
3. Truncated outputs at 100% human that are repetition loops: the loop rule already
   committed in `audit/lora_math_20261107/compare_math.py`.

Usage: .venv/bin/python audit/eacl_table_check_20261201/unsourced.py   (from the repo root)
"""

from collections import Counter
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOSE = ROOT / "audit/trace_dose_20261120"
OUT = Path(__file__).resolve().parent / "out" / "unsourced.json"


def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dose = _module(DOSE / "analyze.py", "trace_dose_analyze")
sealed = dose._load_sealed()


def by_id(path):
    return {r["id"]: r for r in (json.loads(line) for line in path.open())}


def b1_orig_correct(rec):
    return rec["expected"] is not None and bool(rec.get("originally_correct"))


def follows(rec):
    return rec["outcome"] == "follows"


def is_repetition_loop(out):
    """Same rule as audit/lora_math_20261107/compare_math.py."""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    has_line_rep = any(c >= 5 for c in Counter(lines).values()) if lines else False
    has_slice_rep = len(out) >= 150 and out[:-150].count(out[-150:-90]) >= 3
    return has_line_rep or has_slice_rep, has_line_rep, has_slice_rep


cells = {(s, r): by_id(DOSE / f"eval_s{s}_r{r}/tuned_interventions.jsonl")
         for s in (0, 1) for r in (0, 25, 50, 75, 100)}

# 1. adapter-level OLS on originally-correct B1 interventions
rows = [{"seed": s, "ratio": r, "follows": follows(rec)}
        for (s, r), recs in cells.items() for rec in recs.values() if b1_orig_correct(rec)]
ols = dose.adapter_level_test(rows)

# 2. paired 0% vs 100%, per seed
paired = {}
for s in (0, 1):
    x, y = cells[(s, 0)], cells[(s, 100)]
    common = sorted(q for q in set(x) & set(y) if b1_orig_correct(x[q]) and b1_orig_correct(y[q]))
    paired[f"seed{s}_r0_vs_r100"] = sealed.paired(x, y, common, follows)

# 3. repetition loops among truncated outputs at 100% human
loops = {}
for s in (0, 1):
    truncated = [e for e in by_id(DOSE / f"eval_s{s}_r100/tuned.jsonl").values() if e["truncated"]]
    flags = [is_repetition_loop(e["output"]) for e in truncated]
    loops[f"seed{s}"] = {"truncated": len(truncated),
                         "loop": sum(f[0] for f in flags),
                         "line_rep_only_rule": sum(f[1] for f in flags),
                         "slice_rep_only_rule": sum(f[2] for f in flags)}
loops["pooled"] = {k: loops["seed0"][k] + loops["seed1"][k] for k in loops["seed0"]}

result = {
    "status": "post-hoc; definitions chosen after seeing the paper's numbers (2026-12-01)",
    "originally_correct_b1_adapter_ols": ols,
    "originally_correct_b1_paired": paired,
    "truncated_r100_repetition_loops": loops,
}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(result, indent=2, default=float) + "\n")
print(json.dumps(result, indent=2, default=float))
