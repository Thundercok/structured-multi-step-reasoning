# Loop probe (exploratory smoke), 2026-12-05

Question: with NO training, does re-running a block of layers (shared weights) change GSM8K accuracy of a
small model? Inkling-style "loop the middle" vs looping early/late blocks.

- Model: mlx-community/Qwen2.5-0.5B-Instruct-4bit (24 layers). Prompt: plain chat, "Solve step by step. End with
  'Answer: <number>'". Greedy, max 400 tokens. Same prompt for every config.
- Data: data/structured_gsm8k_v1/dev.jsonl (100 q, train-derived; official test NOT read). Dev was already
  seen in earlier work, so this is exploratory only.
- Configs (block, loops k): base; mid 6-17 x2, x3; early 0-5 x2, x3; late 18-23 x2, x3.
- Metric: exact match of the last number in the output vs gold. Exact two-sided McNemar vs base.
- Prediction written before running: untrained looping lowers accuracy as k grows; mid hurts least.
  A config beating base with p<0.05 would be a surprise and still only exploratory (n=100, 1 model).
- This says nothing about a TRAINED looped model; it is the zero-training baseline for that.
