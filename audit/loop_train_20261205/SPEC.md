# Trained loop vs no loop (exploratory), 2026-12-05

Question: if the SAME small model is fine-tuned with the middle block (layers 6-17) run twice (shared weights),
vs fine-tuned without the loop, does the looped model reach equal/better GSM8K dev accuracy? The untrained loop
probe (../loop_probe_20261205) broke the model (0-2/100 vs 33), so this tests whether training repairs it.

- Model: mlx-community/Qwen2.5-0.5B-Instruct-4bit, LoRA (rank 8, all 24 layers, scale default), same seed.
- Data: data/structured_gsm8k_v1/train.jsonl (7059 train-derived rows, Step/Calc/think format). Official test not read.
- Arms (identical data order, iters=800, batch 4, lr 1e-4, max_seq 512): A = no loop, B = mid 6-17 x2.
- Eval: data/structured_gsm8k_v1/dev.jsonl (100 q, already seen earlier -> exploratory), greedy, max 400 tokens,
  prompt = chatml user question only (same as training). Metric: number after last "Answer:" == gold.
- Reading rule: exact two-sided McNemar A vs B, alpha .05. B-A >= +5 q and p<.05 -> "loop helped at this scale";
  |B-A| small / p>=.05 -> indistinguishable (n=100, 1 seed, 1 model: says nothing about large models);
  B much worse -> loop not repaired by LoRA 800 iters (not evidence against loops in general: LoRA is a weak repair).
- Not measured here: whether intermediate steps drive the answer (the user's real criterion). Next step if A,B fine.
