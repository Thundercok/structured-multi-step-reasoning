#!/usr/bin/env bash
# Re-run every analysis behind the numbers in docs/paper/eacl2027_srw/main.tex from the raw
# eval and intervention files, then compare the paper against the fresh outputs.
#
# Some analysis scripts write their committed results file in place (trace_dose analyze.py,
# decompose_continuations.py, posthoc_base.py, and the GSM-Plus / trace_source scripts when run
# on their own folder). That is intended: `git diff` on those files afterwards is the
# reproduction check. An empty diff means the committed results are exactly reproducible.
#
# Usage: bash audit/eacl_table_check_20261201/run.sh   (from the repo root, no model needed)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
RUN="$ROOT/audit/eacl_table_check_20261201"
OUT="$RUN/out"
A="$ROOT/audit"
PY="$ROOT/.venv/bin/python"
mkdir -p "$OUT"
cd "$ROOT"

echo "[1/9] sealed GSM8K test: primary (cf, plain)"
"$PY" "$A/gsm8k_sealed_test_20261111/analyze.py" "$A/gsm8k_sealed_test_20261111/eval_cf" \
  "$A/gsm8k_sealed_test_20261111/eval_plain" --out "$OUT/sealed_primary.json" > /dev/null
echo "[2/9] sealed GSM8K test: with base_prefill"
"$PY" "$A/gsm8k_sealed_test_20261111/analyze.py" "$A/gsm8k_sealed_test_20261111/eval_cf" \
  "$A/gsm8k_sealed_test_20261111/eval_plain" "$A/gsm8k_sealed_test_20261111/eval_base" \
  --out "$OUT/sealed_full.json" > /dev/null
echo "[3/9] sealed GSM8K test: post-hoc base comparison (writes in place)"
"$PY" "$A/gsm8k_sealed_test_20261111/posthoc_base.py" > "$OUT/sealed_posthoc_base.json"
echo "[4/9] GSM-Plus 500 replication (H1, H2)"
"$PY" "$A/gsm_plus_replication_20261114/analyze.py" > "$OUT/gsm_plus_500.json"
echo "[5/9] GSM-Plus 819 holdout (H1)"
"$PY" "$A/gsm_plus_h1_holdout_20261115/analyze.py" > "$OUT/gsm_plus_819.json"
echo "[6/9] trace source H3, seed 0 and seed 1"
"$PY" "$A/trace_source_20261117/analyze.py" > "$OUT/trace_source_s0.json"
"$PY" "$A/trace_source_20261117/analyze.py" "$A/trace_source_seed1_20261119" > "$OUT/trace_source_s1.json"
echo "[7/9] trace dose H4 (GLMM fits take a few minutes)"
"$PY" "$A/trace_dose_20261120/analyze.py" "$A/trace_dose_20261120" > "$OUT/trace_dose.json" 2> "$OUT/trace_dose.err"
echo "[8/9] trace dose continuation decomposition (post-hoc)"
"$PY" "$A/trace_dose_20261120/decompose_continuations.py" > /dev/null
cp "$A/trace_dose_20261120/decomposition.json" "$OUT/decomposition.json"
echo "[9/9] numbers with no committed script (post-hoc, writes out/unsourced.json)"
"$PY" "$RUN/unsourced.py" > /dev/null

echo
echo "== Reproduction: committed results files changed by the re-run (empty = exact) =="
git -C "$ROOT" diff --stat -- \
  "$A/gsm8k_sealed_test_20261111/posthoc_base.json" \
  "$A/gsm_plus_replication_20261114/results.json" \
  "$A/gsm_plus_h1_holdout_20261115/results.json" \
  "$A/trace_source_20261117/results.json" \
  "$A/trace_dose_20261120/results.json" \
  "$A/trace_dose_20261120/decomposition.json"

echo
echo "== Paper vs fresh outputs =="
"$PY" "$RUN/check_tables.py" | tee "$RUN/check.txt"
