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

## Phase 3 — Verifier-Guided RL (GRPO) (Next)
- **Research question:** Does direct policy optimization against the deterministic SLSC verifier break past the Phase-2 SFT ceiling on `All` and `inform`-turn precision?
- **Minimal verifier reward (avoiding over-parameterized multi-term tuning):**
  - $R = \mathbb{I}[\text{All} = \text{True}] + 0.5 \cdot \text{binary\_acc} - 0.5 \cdot \mathbb{I}[\text{hard\_conflict} > 0]$ (calibrated strictly on dev, never test).
- **Required baselines:** `Base`, `Base + Verifier (k=5)`, `SLSC-STaR (SFT)`, `SLSC-STaR + Verifier (k=5)`, `SLSC-GRPO (k=1 & k=5)`.

## Phase 4 — Generalization & OOD Stress-Testing (Planned)
- Evaluate on longer `full_context` FANToM conversations, multi-party belief updates (`BeliefQ`), and additional ToM benchmarks (`OpenToM`, `Hi-ToM`, `BigToM`) plus Nickel et al. perturbations.
