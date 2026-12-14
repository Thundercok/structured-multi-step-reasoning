# Activation Steering Preregistered Results (2026-12-14)

**Status:** Stopped early — preregistered null result at primary condition (`L32`, `alpha=1.0`).

## Protocol & Amendments
- Preregistration: [steer_vector_prereg.md](file:///Users/thundercock2/Documents/Github/structured-multi-step-reasoning/docs/steer_vector_prereg.md) (signed at `32224ad`, D2 amended at `42e755b`).
- D2 amendment: Candidate layers changed from `12, 18, 24` to `28..35` after extraction on `12, 18, 24` yielded `vector_norm = 0.0` (both LoRA adapters only modify layers 28–35).

## Extraction (`heldout_tail`, n = 63)
From [extract_report.json](file:///Users/thundercock2/Documents/Github/structured-multi-step-reasoning/audit/steer_20261214/extract_report.json):
- Selected layer (D4 rule, closest `vector_norm / state_norm` to `0.5`): **Layer 32** (`vector_norm = 193.59`, `state_norm = 582.66`, `ratio = 0.3322`).

## Evaluation (`dev`, n = 134)
From [summary.json](file:///Users/thundercock2/Documents/Github/structured-multi-step-reasoning/audit/steer_20261214/summary.json):

| Condition | n | `follows` | `follows_rounded` | `follows_approximate` | `reverted` | `other` | `moved` | `no_answer` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `diff_L32_a0` ($\alpha = 0$) | 134 | 98 (73.1%) | 18 | 2 | 4 | 9 | 3 | 0 |
| `diff_L32_a1` ($\alpha = 1$) | 134 | 96 (71.6%) | 14 | 2 | 7 | 12 | 3 | 0 |

## Conclusion
- Adding the extracted difference vector at Layer 32 ($\alpha = 1.0$) did not improve counterfactual step-following (`follows`: 98 → 96; `reverted`: 4 → 7; `other`: 9 → 12).
- Remaining sweep conditions (`alpha` values and random-vector controls) were stopped early per user decision.
