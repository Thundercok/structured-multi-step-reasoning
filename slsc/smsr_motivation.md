# Empirical Motivation from `structured-multi-step-reasoning` (EACL 2027 SRW)

Distilled from the frozen EACL 2027 SRW study (`Thundercok/structured-multi-step-reasoning`, tag `eacl2027-srw-final`, Qwen3-8B on GSM8K & GSM-Plus). All numbers below come directly from the audited results in that repository.

## 1. Verified Findings

- **Standard SFT (`Plain`) degrades step-faithfulness (H2, replicated):**
  - On GSM-Plus (185 shared items), `Plain` follows an edited intermediate `Calc` step less often than the untuned base model (`142/185` vs `159/185`, $p = 0.0076$).
  - Across training steps on 500 GSM-Plus items (`sft_dose_response`), descriptive follow-rate drops from `84%` (base) → `77%` (50) → `73%` (200) → `73%` (1,000) → `71%` (2,000).
- **Counterfactual SFT (`CF`) does not reliably solve unfaithfulness (H1, mixed / non-replicating):**
  - On GSM8K sealed test (1,319 items; 671 shared), `CF` beats `Plain` on following edited steps (`81.1%` vs `76.3%`, $p = 0.0018$), **but** on 441 shared items it still sits below the untuned base model (`82.1%` vs `85.3%`, `Plain = 78.5%`).
  - Both fine-tuned models lose substantial accuracy relative to base (`CF = 79.8%`, `Plain = 78.8%` vs `Base = 88.5%`, i.e., `-8.7` to `-9.7` points).
  - On GSM-Plus, H1 **fails to replicate** in both batches (`500` items: $p = 0.69$; `819` items: $p = 0.51$; pooled `+1.4` pts, 95% CI `[-1.6, +4.5]`).
- **Trace-source SFT effects are stack/quantization-sensitive and leave format fragility unresolved (H4–H7, 2026-11-23 to 2026-12-01):**
  - **H4 (`Qwen3-8B-4bit` MLX, 229 pairs, 5 mixtures, 500 GSM-Plus items):** Increasing human-trace fraction reduces B1 step-following (`89.4%` at 0% human → `80.1%` at 100% human; adapter-level OLS slope `−0.6489`, `SE = 0.1206`, `t(7) = −5.380`, $p = 0.00103$; Seed 0 endpoint `+14.3` pp, $p = 1.94 \times 10^{-5}$).
  - **H5 (`Llama-3.1-Tulu-3-8B` `fp16`, 500 GSM-Plus items):** Mixed replication (`supported_one_seed_holm`): Seed 0 `+9.9` pp ($p = 0.0213$, $n = 101$), Seed 1 `−2.7` pp ($p = 0.5078$, $n = 110$); mechanism (`derailed`) non-significant ($p \ge 0.22$).
  - **H6 (`Qwen/Qwen3-8B` `fp16`, 194 strict `Calc`-clean pairs, 319 fresh GSM-Plus items):** Gap disappears (`not_distinguishable`): Seed 0 `−3.3` pp ($p = 0.5078$, $n = 92$), Seed 1 `−1.3` pp ($p = 1.000$, $n = 79$). Unpaired B1 rates `84.0%–86.8%`, while `format_valid` remains only `50.8%–61.8%` (`162–197/319`).
  - **H7 (`Qwen/Qwen3-8B` `fp16`, original 229 uncleaned pairs, same 319 fresh GSM-Plus items):** Also `not_distinguishable`: Seed 0 `+6.5` pp ($p = 0.1094$, $n = 93$), Seed 1 `−2.6` pp ($p = 0.6875$, $n = 78$). Together, H6 and H7 rule out the 35 noisy `Calc:` pairs as the sole driver and show that the strong H4 gap is sensitive to `4-bit` quantization / MLX vs. `fp16` PyTorch.

## 2. Direct Implications for SCCR / SLSC (and Phase-2 Small-Model Training)

1. **Why externalize state instead of relying only on token-level SFT:** Even explicit `Step`/`Calc` formatting plus counterfactual or trace-source LoRA cannot guarantee causal adherence across precisions (`4-bit` vs. `fp16`), and still leaves ~38–49% format violations on fresh items. Moving state evolution into an **external deterministic runtime** (SCCR / SLSC) guarantees causal adherence to committed state transitions by construction.
2. **How SLSC feeds back into building a stronger small model (Phase 2):** Once SLSC's deterministic verifier and event-level merging are validated (Gate 7.1), verified event traces and `All`-metric rewards from SLSC can directly supervise or RL-train a compact model (`4B–8B`), respecting the `4-bit` self-trace lesson when quantizing.
3. **Methodological standards to carry over:**
   - **Preregistration before running** (`docs/*_prereg.md` committed before execution) — directly applied to SLSC Gate 7.1.
   - **Sealed test sets & raw audit trails** (`audit/*/RESULTS.md` + reproducible scripts).
   - **Honest reporting of null/negative replications** (same discipline as H6/H7 and `phase1_swe_harness/docs/WHAT_WORKS.md`).
4. **Compact-agent lessons carried over from the Gemma 4 Developer Agent competition (2026-11–12):**
   - **Shorter, bounded thinking wins (`think=1024` > `4096`):** longer unconstrained token reasoning does not reliably improve accuracy.
   - **Multi-attempt + selection (`v40_best_of_2`: `1/24` vs `v36`: `0/24`):** generating diverse candidates and selecting beats a single greedy trajectory — directly motivating multi-parse SLSC.
   - **Minimal structure beats brittle prompt layering (`v14`: `0.06` vs `v18d`/`v25`/`v36`: `0.03`):** keep the harness interface minimal and deterministic rather than stacking complex prompt stages.
