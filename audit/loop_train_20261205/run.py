import json, re, sys, time, math, types
from pathlib import Path
import mlx.core as mx, mlx.optimizers as optim
from mlx_lm import load, generate
from mlx_lm.sample_utils import make_sampler
from mlx_lm.tuner.utils import linear_to_lora_layers
from mlx_lm.tuner.trainer import train, TrainingArgs
from mlx_lm.tuner.datasets import load_dataset, CacheDataset
arm, iters = sys.argv[1], int(sys.argv[2]); limit = int(sys.argv[3]) if len(sys.argv)>3 else 100
out = Path(__file__).parent; M="/Users/thundercock2/.cache/huggingface/hub/models--mlx-community--Qwen2.5-0.5B-Instruct-4bit/snapshots/a5339a4131f135d0fdc6a5c8b5bbed2753bbe0f3"
mx.random.seed(0)
model, tok = load(M); model.freeze()
linear_to_lora_layers(model, 24, {"rank":8,"scale":20.0,"dropout":0.0,"keys":None})
inner = model.model; orig = list(inner.layers)
if arm=="B": inner.layers = orig[:6] + orig[6:18]*2 + orig[18:]
a = types.SimpleNamespace(data="data/structured_gsm8k_v1", train=True, test=False, hf_dataset=False, mask_prompt=False)
tr, va, _ = load_dataset(a, tok)
ad = out/f"adapter_{arm}.safetensors"
t=time.time()
train(model, optim.Adam(learning_rate=1e-4), CacheDataset(tr), CacheDataset(va),
      args=TrainingArgs(batch_size=4, iters=iters, val_batches=10, steps_per_report=20, steps_per_eval=200,
                        steps_per_save=200, max_seq_length=512, adapter_file=str(ad), grad_checkpoint=True))
print(f"train {arm} {time.time()-t:.0f}s", flush=True)
model.eval()
rows=[json.loads(l) for l in open("data/structured_gsm8k_v1/dev.jsonl")][:limit]
def num(s):
    m=re.findall(r"-?\d[\d,]*\.?\d*", s.replace("$","")); return m[-1].replace(",","").rstrip(".") if m else None
def same(p,g):
    try: return p is not None and abs(float(p)-float(g.replace(",","")))<1e-6
    except: return False
f=open(out/f"eval_{arm}.jsonl","w"); ok=[]
for r in rows:
    p=f"<|im_start|>user\n{r['question']}<|im_end|>\n<|im_start|>assistant\n"
    o=generate(model,tok,prompt=p,max_tokens=400,sampler=make_sampler(temp=0.0))
    c=same(num(o.split("Answer:")[-1]) if "Answer:" in o else None, r["answer"]); ok.append(c)
    f.write(json.dumps({"id":r["id"],"out":o,"gold":r["answer"],"correct":c})+"\n"); f.flush()
print(f"EVAL {arm} {sum(ok)}/{len(ok)}", flush=True)
