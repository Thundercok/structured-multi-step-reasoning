# SLSC Research Roadmap (4-Phase Track)

Unified continuation of `Thundercok/structured-multi-step-reasoning` after H1–H7 counterfactual trace-faithfulness studies (see [`smsr_motivation.md`](smsr_motivation.md)).

## Phase 1 — State Protocol & Deterministic Verifier Validation (Done)
- **Code & Spec:** [`runtime.py`](runtime.py), [`formal_spec_v01.md`](formal_spec_v01.md), [`gate71_prereg.md`](gate71_prereg.md), [`tests/test_slsc_runtime.py`](../tests/test_slsc_runtime.py).
- **Verified findings (`N = 100` fresh FANToM conversations, `conv_id` `#30..#129`, `Qwen3-8B-4bit`, `k = 5`):**
  - `whole_structure_vote` (`45%` `All`) outperforms `single_greedy` (`42%`) and hand-tuned event merging (`42%`) on frozen `Qwen3-8B` → drop event-merging complexity for frozen inference.
  - **Strong epistemic calibration signal:** consensus-derived labels separate `binary` error cleanly (`verified` `16.9%` vs `low` `56.7%` → **`+39.8 pp`** gap, 3.35× relative error across 700 questions).

## Phase 2 — Verifier-Guided Supervised Baseline: SLSC-STaR (Done on Kaggle `2×T4`)
- **Preregistration:** [`phase2_star_prereg.md`](phase2_star_prereg.md) (`concacmemay/slsc-phase2-star-qwen3`, results in `audit/slsc_phase2_star_20261202/run_slsc_p2/results.json`).
- **Setup:** Rejection-sampling SFT (`Qwen/Qwen3-8B` `fp16`, 2 seeds) on `72` self-generated state-transition traces certified clean by `slsc/runtime.py` (`All = True`, `0` conflicts, `0` assumptions) from `conv_id` `#0..#129`.
- **Sealed test results (`123` completely unseen conversations, `1,028` binary questions):**
  - `Base`: `k=1` `All = 41.5%` (`51/123`), `k=5` `All = 44.7%` (`55/123`), `k=5` `binary = 81.7%`; calibration gap `+19.4 pp` (`14.6%` vs `34.0%`).
  - `SLSC-STaR s0`: `k=1` `All = 43.1%` (`+1.6 pp`, `p = 0.875`), `k=5` `All = 39.8%`, `k=5` `binary = 77.2%`; calibration gap **`+35.0 pp`** (`14.2%` vs `49.2%`).
  - `SLSC-STaR s1`: `k=1` `All = 46.3%` (`+4.9 pp`, `p = 0.430`), `k=5` `All = 45.5%`, `k=5` `binary = 78.4%`; calibration gap **`+34.5 pp`** (`11.5%` vs `46.0%`).
  - **Pre-registered verdict:** `not_distinguishable` on `All` (small positive-only SFT lacks negative penalty for post-join `inform` false positives), while **consensus epistemic calibration replicated strongly across all 3 disjoint splits** (`N=30` → `N=100` → `N=123` sealed).

## Phase 3 — Verifier-Guided RL: SLSC-GRPO (Done on Kaggle `2×T4`)
- **Preregistration:** [`phase3_grpo_prereg.md`](phase3_grpo_prereg.md) (`concacmemay/slsc-phase3-grpo-qwen3`, results in `audit/slsc_phase3_grpo_20261202/run_slsc_p3/results.json`).
- **Setup:** On-policy GRPO (`Qwen/Qwen3-8B` `fp16`, 2 seeds, `441` train items across `130` opened `conv_id`s, `G = 4`, `120` steps, KL $\beta = 0.04$, reward $R = 1.0\cdot\text{All} + 0.5\cdot\text{binary} - 0.5\cdot\text{conflict/empty}$).
- **Sealed test results (`123` conversations, `1,028` binary questions):**
  - `SLSC-GRPO s0`: `k=1` `All = 44.7%` (`55/123`, matching `Base k=5` at 1/5 compute; `+3.3 pp` vs `Base k=1`, `7–3`, `p = 0.344`), `k=5` `binary = 80.7%`, calibration gap **`+29.7 pp`** (`14.1%` vs `43.8%`).
  - `SLSC-GRPO s1`: `k=1` `All = 43.9%` (`54/123`, `+2.4 pp` vs `Base k=1`, `7–4`, `p = 0.549`), `k=5` `binary = 80.9%`, calibration gap **`+38.3 pp`** (`13.0%` vs `51.2%`, 3.95× relative error across 84% verified coverage).
  - **Pre-registered verdict:** `not_distinguishable` on `All`, while avoiding SFT's `binary` drop (`80.9%` vs SFT `77.2%–78.4%`) and achieving the strongest epistemic calibration (`+38.3 pp`).
  - **Key RL diagnostic (`train_meta.json`):** **`74%` (`89/120`, s0) and `65%` (`78/120`, s1)** of GRPO steps had **zero group variance (`std_r = 0`)** and were skipped → only `31–42` real gradient updates occurred! Length split (`median = 19` turns) shows `Base` collapses on long conversations (`53.7%` short → `33.9%` long).

## Phase 3b — DAPO-Style Dynamic-Filtering GRPO (Next)
- Fix the `65–74%` zero-variance collapse by **dynamic sampling / filtering** (only take gradient steps on non-zero-variance groups, `G = 6`, `temp = 0.9`, targeting `100` *actual* non-zero-variance updates rather than `120` raw steps) and evaluate on the same sealed `123`-conversation benchmark + `full_context` length stress-test.

## Phase 4 — Generalization & OOD Stress-Testing (Planned)
- Evaluate on longer `full_context` FANToM conversations, multi-party belief updates (`BeliefQ`), and additional ToM benchmarks (`OpenToM`, `Hi-ToM`, `BigToM`) plus Nickel et al. perturbations.
