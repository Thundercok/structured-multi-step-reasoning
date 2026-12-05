# Pre-Registration: SLSC Phase 4 — Zero-Shot OOD Transfer & Calibration on OpenToM

- **Date:** 2026-12-04
- **Parent track:** `Thundercok/structured-multi-step-reasoning` (`slsc/`)
- **Dataset:** `SeacowX/OpenToM` (`opentom.json`, ACL 2024), SHA-256 `11de58a9950e09d13f08df14dd595c101d4b5c183ed1ac5d0647d181c3676bf2`.
- **Subset:** Coarse-grained binary first-order location accessibility (`question.type == "location-fo"` and `question.answer in {"Yes", "No"}`, `1,192` total records).
- **Evaluation sample:** Deterministic stratified sample (`seed = 42`, **`N = 500`** unique items) balanced across the three observed strata:
  - `(No, observed=True)`: 200 items (true-belief moved)
  - `(No, observed=False)`: 150 items (mover's own perspective, unobserved by other)
  - `(Yes, observed=False)`: 150 items (false-belief: observer did not witness move)
- **Zero-shot constraint:** **Zero training or prompt-tuning on OpenToM.** Evaluates frozen `Qwen/Qwen3-8B` (`Base`) and the exact Phase 3b LoRA adapters (`dapo_s0`, `dapo_s1` from `concacmemay/slsc-phase3b-dapo-qwen3`) trained exclusively on FANToM (`conv_id` `#0..#129`).

## Protocol Mapping (Unmodified Deterministic State Replay)
1. Split each OpenToM `narrative` into numbered sentences (`Turn 1..T`).
2. Extract structured `enter / leave / inform` events using the exact SLSC state-transition schema, treating the object-movement action (`<mover> moves <eoi> from <original_place> to <move_to_place>`) as the target `inform` topic.
3. Replay events deterministically via `slsc.runtime.replay_state`:
   - If target character `knows == True` → predict `"No"` (knows object is no longer at initial location).
   - If target character `knows == False` → predict `"Yes"` (believes object is still at initial location).
4. Run `k = 1` (greedy, `T = 0`) and `k = 5` (1 greedy + 4 stochastic at `T = 0.7`, `whole_structure_vote`) to compute both accuracy and consensus epistemic calibration (`verified` vs `low`).

## Pre-Registered Hypotheses & Decision Rules ($\alpha = 0.05$, two-sided exact McNemar)
- **`H_P4_a` (Zero-shot OOD accuracy):** `SLSC-DAPO` beats `Base` on OpenToM `N = 500` at `k = 1` (primary) and `k = 5` (secondary).
  - *Supported:* both seeds exceed `Base` with McNemar `p < 0.05` on `k = 1`.
  - *Partially supported:* both seeds positive and at least one seed `p < 0.05`.
  - *Not distinguishable / Falsified:* neither seed reaches `p < 0.05` or either seed degrades significantly.
- **`H_P4_b` (Zero-shot OOD epistemic calibration):** Across `k = 5`, consensus `low` error rate exceeds `verified` error rate by **`≥ +15.0 pp`** on both `Base` and `SLSC-DAPO`.
- **Descriptive diagnostics:** Separate accuracy on false-belief (`Yes, observed=False`, `n = 150`) vs true-belief (`No`, `n = 350`) and parse non-empty rate.
