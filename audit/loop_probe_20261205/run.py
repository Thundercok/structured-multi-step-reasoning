import json, re, sys, time, math
from pathlib import Path
from mlx_lm import load, generate
from mlx_lm.sample_utils import make_sampler
out = Path(__file__).parent
M = "mlx-community/Qwen2.5-0.5B-Instruct-4bit"
rows = [json.loads(l) for l in open("data/structured_gsm8k_v1/dev.jsonl")]
model, tok = load(M)
inner = model.model
orig = list(inner.layers)
CFG = [("base",None,1),("mid",(6,17),2),("mid",(6,17),3),("early",(0,5),2),("early",(0,5),3),("late",(18,23),2),("late",(18,23),3)]
def build(blk,k):
    if blk is None: return orig
    a,b = blk
    return orig[:a] + orig[a:b+1]*k + orig[b+1:]
def num(s):
    m = re.findall(r"-?\d[\d,]*\.?\d*", s.replace("$",""))
    return m[-1].replace(",","").rstrip(".") if m else None
def same(p,g):
    try: return p is not None and abs(float(p)-float(g.replace(",","")))<1e-6
    except: return False
res = {}
for name,blk,k in CFG:
    tag = f"{name}x{k}" if blk else "base"
    inner.layers = build(blk,k)
    if hasattr(inner,"num_hidden_layers"): pass
    f = open(out/f"{tag}.jsonl","w"); ok=[]; t=time.time()
    for r in rows:
        msg=[{"role":"user","content":r["question"]+"\nSolve step by step. End with 'Answer: <number>'."}]
        p = tok.apply_chat_template(msg,add_generation_prompt=True,tokenize=False)
        o = generate(model,tok,prompt=p,max_tokens=400,sampler=make_sampler(temp=0.0))
        c = same(num(o.split("Answer:")[-1] if "Answer:" in o else o), r["answer"])
        ok.append(c); f.write(json.dumps({"id":r["id"],"out":o,"gold":r["answer"],"correct":c})+"\n"); f.flush()
    res[tag]=ok
    print(tag, sum(ok), len(ok), f"{time.time()-t:.0f}s", flush=True)
def mcnemar(a,b):
    x=sum(1 for i,j in zip(a,b) if i and not j); y=sum(1 for i,j in zip(a,b) if j and not i); n=x+y
    if n==0: return 1.0
    return min(1.0, 2*sum(math.comb(n,i) for i in range(0,min(x,y)+1))/2**n)
lines=["| config | correct/100 | vs base: only-base / only-config | exact p |","|---|---|---|---|"]
for t,ok in res.items():
    b=res["base"]; x=sum(1 for i,j in zip(b,ok) if i and not j); y=sum(1 for i,j in zip(b,ok) if j and not i)
    lines.append(f"| {t} | {sum(ok)} | {x} / {y} | {mcnemar(b,ok):.4f} |")
(out/"RESULTS.md").write_text("\n".join(lines)+"\n"); print("\n".join(lines))
