"""Compare every checkable number in docs/paper/eacl2027_srw/main.tex with fresh analysis outputs.

Run through run.sh, which first regenerates out/*.json from the raw eval and intervention files.
Paper values are written below exactly as printed in main.tex (as strings), so the comparison
rounds the fresh value to the precision the paper shows.

Status per line:
  ok        fresh value rounds to the printed value
  MISMATCH  it does not
  NO SOURCE no committed script or results file produces this number
"""

from decimal import ROUND_HALF_UP, Decimal
import json
import math
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "out"
AUDIT = HERE.parent

rows = []  # (section, label, paper, fresh, status)


def load(name):
    return json.loads((OUT / name).read_text())


def matches(paper: str, value: float) -> bool:
    """True if `value` rounds to the number printed in the paper as `paper`.

    `paper` is the string exactly as printed: "671", "81.1", "-0.649", "+4.8", "0.0010", "1.9e-5".
    """
    # Exact match at the printed precision, rounding half up (how a reader rounds by hand).
    # No one-unit tolerance: a last-digit slip is exactly the kind of error this audit looks for.
    printed = paper.strip().lstrip("+").lower()
    fresh = Decimal(repr(float(value)))
    if "e" in printed:  # scientific: compare mantissas at the paper's exponent
        mantissa, exponent = printed.split("e")
        printed, fresh = mantissa, fresh.scaleb(-int(exponent))
    target = Decimal(printed)
    step = Decimal(1).scaleb(min(target.as_tuple().exponent, 0))
    return fresh.quantize(step, rounding=ROUND_HALF_UP) == target


def check(section, label, paper, value):
    if value is None:
        status = "NO SOURCE"
    else:
        status = "ok" if matches(paper, value) else "MISMATCH"
    rows.append((section, label, paper, value, status))


def exact_spearman_p(ys):
    """Two-sided exact p: share of orderings of ys whose |rho| against rank 0..n-1 is at least the observed."""
    from itertools import permutations

    def rho(seq):
        ranks = sorted(range(len(seq)), key=lambda i: seq[i])
        r = [0] * len(seq)
        for rank, i in enumerate(ranks):
            r[i] = rank
        n = len(seq)
        return 1 - 6 * sum((i - r[i]) ** 2 for i in range(n)) / (n * (n * n - 1))

    obs = abs(rho(ys))
    perms = list(permutations(ys))
    return sum(abs(rho(p)) >= obs - 1e-12 for p in perms) / len(perms)


def pct(k, n):
    return 100.0 * k / n


# ---------------------------------------------------------------- 0. reproduction of committed files

def same(a, b, tol=1e-9):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(a, b, rel_tol=tol, abs_tol=tol)
    return a == b


REPRO = [
    ("sealed_primary.json", AUDIT / "gsm8k_sealed_test_20261111/results_primary.json"),
    ("sealed_full.json", AUDIT / "gsm8k_sealed_test_20261111/results.json"),
    ("trace_source_s1.json", AUDIT / "trace_source_seed1_20261119/results.json"),
]
repro_lines = []
for fresh, committed in REPRO:
    ok = same(load(fresh), json.loads(committed.read_text()))
    repro_lines.append(f"  {'identical' if ok else 'DIFFERENT':9}  {committed.relative_to(AUDIT.parent)}")

# ---------------------------------------------------------------- 1. Table 1: paired McNemar

sealed = load("sealed_primary.json")
sealed_full = load("sealed_full.json")
gp500 = load("gsm_plus_500.json")
gp819 = load("gsm_plus_819.json")
ts0 = load("trace_source_s0.json")
ts1 = load("trace_source_s1.json")
dose = load("trace_dose.json")
dec = load("decomposition.json")
uns = load("unsourced.json")  # post-hoc, see unsourced.py


def paired(label, d, n, fx, fy, delta, p):
    s = "Table 1"
    check(s, f"{label}: n", n, d["n"])
    check(s, f"{label}: follows x %", fx, pct(d["x"], d["n"]))
    check(s, f"{label}: follows y %", fy, pct(d["y"], d["n"]))
    check(s, f"{label}: delta pp", delta, 100 * d["diff"])
    check(s, f"{label}: p", p, d["p"])


paired("H1 GSM8K test", sealed["H1_follows_cf_vs_plain"], "671", "81.1", "76.3", "+4.8", "0.0018")
paired("H1 GSM-Plus 500", gp500["H1_follows_cf_vs_plain"], "262", "75.2", "73.7", "+1.5", "0.689")
paired("H1 GSM-Plus 819", gp819["H1_follows_cf_vs_plain"], "428", "78.5", "77.1", "+1.4", "0.512")
paired("H2 GSM-Plus 500", gp500["H2_follows_plain_vs_base_prefill"], "185", "76.8", "85.9", "-9.2", "0.0076")
paired("H3 s0", ts0["H3_self_vs_human"], "140", "90.0", "81.4", "+8.6", "0.0227")
paired("H3 s1", ts1["H3_self_vs_human"], "144", "91.0", "81.3", "+9.7", "0.0066")
pc = dose["paired_checks"]
paired("H4 s0 0 vs 100", pc["seed0_r0_vs_r100"], "147", "88.4", "74.1", "+14.3", "1.9e-5")
paired("H4 s1 0 vs 100", pc["seed1_r0_vs_r100"], "152", "90.1", "78.3", "+11.8", "1.2e-4")
paired("App. s0 25 vs 75", pc["seed0_r25_vs_r75"], "157", "89.8", "84.7", "+5.1", "0.057")
paired("App. s1 25 vs 75", pc["seed1_r25_vs_r75"], "170", "83.5", "78.8", "+4.7", "0.152")

# ---------------------------------------------------------------- 2. Table 2: adapter-level OLS


def ols(label, d, b, se, t, p):
    s = "Table 2"
    check(s, f"{label}: b", b, d["b_human"])
    check(s, f"{label}: SE", se, d["se_human"])
    check(s, f"{label}: t", t, d["t"])
    check(s, f"{label}: p", p, d["p"])


ols("Primary B1", dose["H4_primary_adapter_level"], "-0.649", "0.121", "-5.38", "0.0010")
ols("Common 59", dose["sensitivity_common_to_all_cells_adapter_level"], "-0.677", "0.156", "-4.34", "0.0034")
ols("Original all-planned", dose["secondary_original_metric_adapter_level"], "-0.659", "0.116", "-5.69", "0.0007")
ols("Derailed (post-hoc)", dec["h4_adapter_ols_all_b1"]["derailed_after_using_new"], "+1.336", "0.261", "+5.12", "0.0014")
ols("Bypass (post-hoc)", dec["h4_adapter_ols_all_b1"]["bypass_or_revert"], "+0.291", "0.281", "+1.04", "0.3347")
ols("originally_correct B1 (post-hoc)", uns["originally_correct_b1_adapter_ols"], "-0.452", "0.188", "-2.40", "0.0475")

# ---------------------------------------------------------------- 3. Numbers in the text

s = "Text H1-H2"
check(s, "sealed CF accuracy %", "79.8", pct(sealed_full["S1_accuracy_cf_vs_plain"]["x"], 1319))
check(s, "sealed Plain accuracy %", "78.8", pct(sealed_full["S1_accuracy_cf_vs_plain"]["y"], 1319))
check(s, "sealed base_prefill accuracy %", "88.5", pct(sealed_full["S2_noninferiority_cf_vs_base_prefill"]["y"], 1319))
ph = load("sealed_posthoc_base.json")
check(s, "post-hoc Plain follows % (shared)", "78.5", pct(ph["follows"]["plain"], ph["shared_all_three"]))
check(s, "post-hoc base follows % (shared)", "85.3", pct(ph["follows"]["base_prefill"], ph["shared_all_three"]))
check(s, "post-hoc Plain vs base p", "0.0003", ph["plain_vs_base_prefill"]["p"])
check(s, "base_prefill anchor follows % (H2 split)", "85.9",
      pct(gp500["H2_follows_plain_vs_base_prefill"]["y"], gp500["H2_follows_plain_vs_base_prefill"]["n"]))
check(s, "base_prefill anchor accuracy %", "84.8", pct(gp500["accuracy"]["base_prefill"]["k"], gp500["questions"]))

s = "Text H4"
cells = dose["H4_primary_adapter_level"]["cells"]
orig_cells = dose["secondary_original_metric_adapter_level"]["cells"]
for r, b1, lg in zip((0, 25, 50, 75, 100),
                     ("89.4", "85.9", "82.9", "83.8", "80.1"),
                     ("2.120", "1.795", "1.571", "1.639", "1.386")):
    c0, c1 = cells[f"s0_r{r}"], cells[f"s1_r{r}"]
    check(s, f"pooled B1 % at {r}%", b1, pct(c0["follows"] + c1["follows"], c0["n"] + c1["n"]))
    check(s, f"mean B1 logit at {r}%", lg, (c0["logit"] + c1["logit"]) / 2)
for seed, r75, r50 in ((0, "85.3", "83.5"), (1, "82.4", "82.3")):
    check(s, f"seed {seed} B1 % at 75%", r75, pct(cells[f"s{seed}_r75"]["follows"], cells[f"s{seed}_r75"]["n"]))
    check(s, f"seed {seed} B1 % at 50%", r50, pct(cells[f"s{seed}_r50"]["follows"], cells[f"s{seed}_r50"]["n"]))
check(s, "original metric mean logit at 0%", "1.830", (orig_cells["s0_r0"]["logit"] + orig_cells["s1_r0"]["logit"]) / 2)
check(s, "original metric mean logit at 100%", "1.115",
      (orig_cells["s0_r100"]["logit"] + orig_cells["s1_r100"]["logit"]) / 2)
sp = dose["descriptive_glmm_original_metric"]["spearman_ratio_means"]
check(s, "original metric Spearman rho", "-1.0", sp["rho"])
# Exact two-sided permutation p for Spearman over the 5 ratio means (scipy's t approximation is unusable at n=5).
_means = [dose["descriptive_glmm_original_metric"]["pooled_by_ratio"][r]["rate"] for r in ("0", "25", "50", "75", "100")]
check(s, "original metric Spearman exact p", "0.017", exact_spearman_p(_means))

desc = dose["descriptive"]
fmt = [desc[k]["format_valid"] for k in desc]
check(s, "format validity min %", "61.2", pct(min(fmt), 500))
check(s, "format validity max %", "68.2", pct(max(fmt), 500))
check(s, "mean accuracy at 0% %", "81.4", pct(desc["s0_r0"]["accuracy"] + desc["s1_r0"]["accuracy"], 1000))
check(s, "mean accuracy at 100% %", "72.0", pct(desc["s0_r100"]["accuracy"] + desc["s1_r100"]["accuracy"], 1000))
trn = {r: desc[f"s0_r{r}"]["truncated"] + desc[f"s1_r{r}"]["truncated"] for r in (0, 25, 50, 75, 100)}
check(s, "truncated at 100% (of 1000)", "85", trn[100])
check(s, "truncated min over 0-75%", "10", min(trn[r] for r in (0, 25, 50, 75)))
check(s, "truncated max over 0-75%", "23", max(trn[r] for r in (0, 25, 50, 75)))
check(s, "truncated 100%: in repetition loops", "67", uns["truncated_r100_repetition_loops"]["pooled"]["loop"])

s = "Text derailment"
pool = dec["h4_pooled_by_ratio"]
used = [100 * pool[r]["used_new_rate"] for r in pool]
check(s, "used-new rate min %", "96.9", min(used))
check(s, "used-new rate max %", "97.8", max(used))
check(s, "bypass % at 0%", "3.2", 100 * pool["0"]["bypass_rate"])
check(s, "bypass % at 100%", "4.5", 100 * pool["100"]["bypass_rate"])
check(s, "derailed count at 0%", "10", pool["0"]["derailed_after_using_new"])
check(s, "B1 n at 0%", "464", pool["0"]["n_b1"])
check(s, "derailed count at 100%", "40", pool["100"]["derailed_after_using_new"])
check(s, "B1 n at 100%", "418", pool["100"]["n_b1"])
check(s, "derailed % at 0%", "2.2", 100 * pool["0"]["derailed_rate"])
check(s, "derailed % at 100%", "9.6", 100 * pool["100"]["derailed_rate"])
check(s, "derailed on originally-correct items p", "0.0154",
      dec["h4_adapter_ols_orig_correct_b1"]["derailed_after_using_new"]["p"])
sb = dec["gsm8k_sealed_test_b1"]
for model, der, byp in (("plain", "8.8", "6.6"), ("base_prefill", "2.6", "5.8")):
    m = sb[model]
    check(s, f"sealed {model} derailed %", der, pct(m["buckets"]["derailed_after_using_new"], m["n_b1"]))
    check(s, f"sealed {model} bypass %", byp, pct(m["buckets"]["bypass_or_revert"], m["n_b1"]))
b1 = {k: pct(sb[k]["buckets"]["follows_exact"], sb[k]["n_b1"]) for k in ("plain", "base_prefill")}
check(s, "sealed Plain minus base B1 pp", "-7.8", b1["plain"] - b1["base_prefill"])
for seed, fx, fy, p in ((0, "90.4", "80.8", "0.0018"), (1, "91.5", "86.0", "0.0391")):
    d = uns["originally_correct_b1_paired"][f"seed{seed}_r0_vs_r100"]
    check(s, f"originally-correct paired s{seed} 0% %", fx, pct(d["x"], d["n"]))
    check(s, f"originally-correct paired s{seed} 100% %", fy, pct(d["y"], d["n"]))
    check(s, f"originally-correct paired s{seed} p", p, d["p"])

s = "Text diagnostics/limitations"
dg, tc = uns["diagnostics"], uns["training_confound"]
check(s, "abstract used-new min %", "97", min(used))  # abstract rounds the range to whole percent
check(s, "abstract used-new max %", "98", max(used))
check(s, "follows drop 0% -> 100% pp", "9.3", dg["follows_drop_pp"])
check(s, "derailed rise pp", "7.4", dg["derailed_rise_pp"])
check(s, "derailment share of drop %", "80", dg["derailed_share_of_drop_pct"])
check(s, "hit expected then overstep at 100%", "8", dg["hit_expected_overstepped"]["100"])
check(s, "hit expected then overstep at 0%", "0", dg["hit_expected_overstepped"]["0"])
check(s, "human train rows, answer not from last Calc", "8", tc["human_decoupled"])
check(s, "self train rows, answer not from last Calc", "0", tc["self_decoupled"])
check(s, "decoupled McNemar p", "0.0078", tc["mcnemar_exact_p"])
for r, paper in (("0", "0"), ("25", "1"), ("50", "3"), ("75", "3"), ("100", "8")):
    check(s, f"decoupled rows at {r}%", paper, tc["decoupled_by_ratio"][r])
check(s, "rows with a Calc-less Step, human", "28", tc["rows_with_calcless_step"]["human"])
check(s, "rows with a Calc-less Step, self", "8", tc["rows_with_calcless_step"]["self"])
check(s, "other continuations at 100%", "37", tc["other_r100"]["n"])
check(s, "other continuations with no Calc line", "0", tc["other_r100"]["no_calc_line_in_continuation"])
check(s, "other continuations, answer not from last Calc", "10", tc["other_r100"]["answer_not_from_last_calc"])
check(s, "training rows after dropping decoupled", "221", 229 - tc["human_decoupled"])
ts_chk = json.loads((HERE.parents[0] / "trace_source_20261117/check.json").read_text())
for src in ("self", "human"):
    check(s, f"H3 {src} rows", "229", ts_chk["rows"][src])
    check(s, f"H3 {src} off-format", "0", ts_chk[src]["off_format"])
    check(s, f"H3 {src} over 512 tokens", "0", ts_chk[src]["over_512"])
check(s, "H3 self mean tokens", "209.4", ts_chk["self"]["tokens_mean"])
check(s, "H3 human mean tokens", "210.2", ts_chk["human"]["tokens_mean"])

# ---------------------------------------------------------------- 4. Appendix: 10-cell table

APPENDIX = {  # Fmt, Acc, Acc%, lo, hi, Trn, Pln, Flg, B1%, All%, fol, rnd, app, rev, oth, mov, noa, Byp, Der
    "s0_r0": "323 411 82.2 78.6 85.3 10 245 10 88.9 85.3 209 12 0 7 7 9 1 8 6",
    "s0_r25": "327 408 81.6 78.0 84.8 6 246 8 87.4 84.6 208 12 1 9 9 6 1 8 9",
    "s0_r50": "337 398 79.6 75.8 82.9 4 253 10 83.5 80.2 203 12 1 16 12 5 4 15 12",
    "s0_r75": "327 388 77.6 73.7 81.0 9 224 7 85.3 82.6 185 8 2 8 17 3 1 6 16",
    "s0_r100": "314 367 73.4 69.4 77.1 35 209 14 80.0 74.6 156 12 1 11 16 9 4 7 19",
    "s1_r0": "341 403 80.6 76.9 83.8 9 236 7 90.0 87.3 206 11 1 7 4 7 0 7 4",
    "s1_r25": "306 405 81.0 77.3 84.2 11 236 7 84.3 81.8 193 11 1 13 10 6 2 12 12",
    "s1_r50": "318 397 79.4 75.6 82.7 6 250 7 82.3 80.0 200 11 0 13 19 5 2 13 19",
    "s1_r75": "319 380 76.0 72.1 79.5 14 238 16 82.4 76.9 183 10 1 11 17 13 3 17 11",
    "s1_r100": "320 353 70.6 66.5 74.4 50 235 12 80.3 76.2 179 10 1 8 21 8 8 12 21",
}
COLS = ("Fmt", "Acc", "Acc%", "Wilson lo", "Wilson hi", "Trn", "Pln", "Flg", "B1%", "All%",
        "fol", "rnd", "app", "rev", "oth", "mov", "noa", "Byp", "Der")
TAX = ("follows", "follows_rounded", "follows_approximate", "reverted", "other", "moved", "no_answer")
for cell, printed in APPENDIX.items():
    d = desc[cell]
    buckets = dec["h4_cells"][cell]["all_b1"]["buckets"]
    fresh = [d["format_valid"], d["accuracy"], pct(d["accuracy"], 500),
             100 * d["accuracy_wilson95"][0], 100 * d["accuracy_wilson95"][1],
             d["truncated"], d["planned"], d["flagged_trace"],
             100 * d["follows_rate_B1"], 100 * d["follows_rate"],
             *[d["taxonomy"].get(t, 0) for t in TAX],
             buckets.get("bypass_or_revert", 0), buckets.get("derailed_after_using_new", 0)]
    for col, paper, value in zip(COLS, printed.split(), fresh):
        check("Appendix table", f"{cell} {col}", paper, value)

s = "Appendix GLMM"
g = dose["descriptive_glmm_B1"]
check(s, "B1 GLMM n obs", "2274", g["H4_glmm_dose"]["n_obs"])
check(s, "B1 GLMM questions", "367", g["H4_glmm_dose"]["n_questions"])
check(s, "B1 GLMM beta", "-1.690", g["H4_glmm_dose"]["beta_human"])
check(s, "B1 GLMM LRT", "36.04", g["H4_glmm_dose"]["lrt_stat"])
check(s, "B1 GLMM p", "1.9e-9", g["H4_glmm_dose"]["p"])
check(s, "B1 GLMM seed 0 beta", "-2.307", g["per_seed_glmm"]["seed0"]["beta_human"])
check(s, "B1 GLMM seed 0 p", "1.0e-6", g["per_seed_glmm"]["seed0"]["p"])
check(s, "B1 GLMM seed 1 beta", "-1.519", g["per_seed_glmm"]["seed1"]["beta_human"])
check(s, "B1 GLMM seed 1 p", "1.2e-4", g["per_seed_glmm"]["seed1"]["p"])
check(s, "B1 GLMM nonlinearity LRT", "7.87", g["nonlinearity_lrt_3df"]["lrt_stat"])
check(s, "B1 GLMM nonlinearity p", "0.049", g["nonlinearity_lrt_3df"]["p"])
g = dose["descriptive_glmm_original_metric"]
check(s, "original GLMM n obs", "2372", g["H4_glmm_dose"]["n_obs"])
check(s, "original GLMM questions", "396", g["H4_glmm_dose"]["n_questions"])
check(s, "original GLMM beta", "-1.762", g["H4_glmm_dose"]["beta_human"])
check(s, "original GLMM LRT", "50.56", g["H4_glmm_dose"]["lrt_stat"])
check(s, "original GLMM p", "1.2e-12", g["H4_glmm_dose"]["p"])
check(s, "original GLMM nonlinearity LRT", "4.56", g["nonlinearity_lrt_3df"]["lrt_stat"])
check(s, "original GLMM nonlinearity p", "0.207", g["nonlinearity_lrt_3df"]["p"])

# ---------------------------------------------------------------- report

print("Reproduction (fresh run vs committed file):")
print("\n".join(repro_lines))
print()
bad = [r for r in rows if r[4] != "ok"]
print(f"{len(rows)} numbers checked: {len(rows) - len(bad)} ok, "
      f"{sum(r[4] == 'MISMATCH' for r in rows)} mismatch, {sum(r[4] == 'NO SOURCE' for r in rows)} no source")
print()
for section, label, paper, value, status in bad:
    fresh = "-" if value is None else f"{value:.6g}"
    print(f"  {status:9}  [{section}] {label}: paper {paper}, fresh {fresh}")
