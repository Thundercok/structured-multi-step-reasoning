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

## 2. Direct Implications for SCCR / SLSC (and PLE)

1. **Why externalize state instead of training faithful CoT traces:** Even explicit `Step`/`Calc` formatting plus counterfactual LoRA cannot make token-level traces reliably causal without sacrificing accuracy. Moving state evolution into an **external deterministic runtime** (SCCR / SLSC) guarantees causal adherence to committed state transitions by construction.
2. **Methodological standards to carry over:**
   - **Preregistration before running** (`docs/*_prereg.md` committed before execution) — directly applied to SLSC Gate 7.1.
   - **Sealed test sets & raw audit trails** (`audit/*/RESULTS.md` + reproducible scripts).
   - **Honest reporting of null/negative replications** (same discipline as `phase1_swe_harness/docs/WHAT_WORKS.md`).
