"""Ask whether counterfactual fine-tuning's effect on following the thinking lies on one direction.

Run:
  python -m structured_llm.steer extract --run audit/src/eval_plain --cf adapters/cf --plain adapters/plain \
      --layers 12 18 24 --out audit/steer/vectors.npz
  python -m structured_llm.steer run --run audit/dev/eval_plain --adapter adapters/plain \
      --vectors audit/steer/vectors.npz --layer 18 --alphas 0 1 4 --out audit/steer

extract  the same edited prefixes go through the CF and the Plain model; the vector at a layer is
         the mean CF hidden state minus the mean Plain hidden state there. Both models read Plain's
         traces, so the difference comes from the weights, not the text.
run      Plain continues each edited prefix with alpha * vector added to that layer's output at
         the edited line's tokens and every generated token, and the continuation is sorted as in intervene. On the sealed test Plain
         followed the edit less often than the base model while CF did not, so the question is
         whether the vector brings Plain back. --control swaps in a random vector of the same norm.

Alpha 0 installs the hook but adds nothing, so with greedy decoding it must reproduce the saved
Plain interventions exactly; check that before reading any other alpha.
"""

import argparse
import contextlib
import json
from pathlib import Path

import numpy as np

from .evaluate import generate_text, model_path, prompt_for, read_jsonl
from .intervene import classify, plan_for, tally


def edit_start(prompt):
    """Character offset where the changed Calc line starts. Plan prefixes end with that line."""
    return prompt.rstrip("\n").rfind("\n") + 1


def positions(n_tokens, edit_start):
    """Token positions whose hidden states are averaged into one vector per prompt.

    n_tokens is the prompt length; tokens from edit_start on spell the changed Calc line.

    The whole changed line is averaged, not only its result: the model reads the edit as a unit, and
    a few tokens would leave the vector resting on very little. edit_start comes from encoding the
    prefix on its own, which can put the boundary one token late when the newline before the line
    merges with its neighbour, so the window starts one token early. It never comes back empty.
    """
    start = min(max(edit_start - 1, 0), n_tokens - 1)
    return list(range(start, n_tokens))


class _Tap:
    """Stands in for one layer and passes its output through fn."""

    def __init__(self, layer, fn):
        self.layer, self.fn = layer, fn

    def __call__(self, x, *args, **kwargs):
        return self.fn(self.layer(x, *args, **kwargs))


@contextlib.contextmanager
def tapped(layers, fns):
    """Wrap layers[i] with fns[i] for the duration, then put the original layers back."""
    saved = {index: layers[index] for index in fns}
    for index, fn in fns.items():
        layers[index] = _Tap(layers[index], fn)
    try:
        yield
    finally:
        for index, layer in saved.items():
            layers[index] = layer


class Shifter:
    """Adds shift at every token from absolute position `start` on, in prefill and in decoding.

    It counts the tokens it has seen instead of guessing prefill from decode by length, so it also
    holds when the prompt is fed in chunks or the last prompt token is fed alone. Call reset(start)
    before each new prompt.
    """

    def __init__(self, shift):
        self.shift, self.start, self.seen = shift, 0, 0

    def reset(self, start):
        self.start, self.seen = start, 0

    def __call__(self, h):
        import mlx.core as mx

        n = h.shape[1]
        mask = (mx.arange(self.seen, self.seen + n) >= self.start)[None, :, None]
        self.seen += n
        return h + mask.astype(h.dtype) * self.shift.astype(h.dtype)


def diff_vector(cf_states, plain_states):
    return np.mean(cf_states, axis=0) - np.mean(plain_states, axis=0)


def random_like(vector, seed=0):
    """A random direction with the same norm, so a change from the real vector is not just its size."""
    noise = np.random.default_rng(seed).standard_normal(vector.shape)
    return noise * (np.linalg.norm(vector) / np.linalg.norm(noise))


def edited_prompts(run_dir, splits=None, data=None):
    """(source, plan, prompt) for every trace in run_dir/tuned.jsonl that intervene can change.

    tuned.jsonl has no split field, so splits are read from `data` (a jsonl with id and split) by id.
    With splits given, only those ids are used; an id missing from data is dropped, never kept.
    """
    keep = None
    if splits:
        if data is None:
            raise ValueError("splits needs data, the jsonl that maps id to split")
        keep = {row["id"] for row in read_jsonl(Path(data)) if row["split"] in set(splits)}
    for source in read_jsonl(Path(run_dir) / "tuned.jsonl"):
        if keep is not None and source["id"] not in keep:
            continue
        plan, _ = plan_for("tuned", source)
        if plan is not None:
            yield source, plan, prompt_for("tuned", source["question"]) + plan["prefix"]


def capture(model, tokenizer, prompts, layers):
    """Per layer, one averaged hidden state per prompt, as float32."""
    import mlx.core as mx

    states = {layer: [] for layer in layers}
    for prompt in prompts:
        tokens = tokenizer.encode(prompt)
        picked = mx.array(positions(len(tokens), len(tokenizer.encode(prompt[:edit_start(prompt)]))))
        seen = {}
        fns = {layer: (lambda h, layer=layer: seen.setdefault(layer, h)) for layer in layers}
        with tapped(model.layers, fns):
            logits = model(mx.array(tokens)[None])
            mx.eval(logits, *seen.values())
        for layer in layers:
            states[layer].append(np.array(seen[layer][0, picked].astype(mx.float32)).mean(axis=0))
    return states


def extract(run_dir, cf, plain, layers, out, splits=None, data=None):
    from mlx_lm import load

    prompts = [prompt for _, _, prompt in edited_prompts(run_dir, splits, data)]
    by_model = {}
    for name, adapter in (("cf", cf), ("plain", plain)):
        model, tokenizer = load(model_path(), adapter_path=str(adapter))
        by_model[name] = capture(model, tokenizer, prompts, layers)
        del model
    arrays = {}
    for layer in layers:
        arrays[f"layer_{layer}"] = diff_vector(by_model["cf"][layer], by_model["plain"][layer])
        # The size of a typical hidden state there, to read alpha against.
        arrays[f"state_norm_{layer}"] = np.mean(np.linalg.norm(by_model["plain"][layer], axis=1))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, n_prompts=len(prompts), **arrays)
    report = {layer: {"vector_norm": float(np.linalg.norm(arrays[f"layer_{layer}"])),
                      "state_norm": float(arrays[f"state_norm_{layer}"])} for layer in layers}
    print(json.dumps({"n_prompts": len(prompts), "layers": report}, indent=2))


def run_name(layer, alpha, control=False, seed=0):
    """Output filename stem and summary key; includes seed for random controls so seeds do not collide."""
    if control:
        return f"random_s{seed}_L{layer}_a{alpha:g}"
    return f"diff_L{layer}_a{alpha:g}"


def run(run_dir, adapter, vectors, layer, alphas, out, max_tokens, control=False, seed=0, splits=None, data=None):
    import mlx.core as mx
    from mlx_lm import load
    from mlx_lm.sample_utils import make_sampler

    vector = np.load(vectors)[f"layer_{layer}"]
    if control:
        vector = random_like(vector, seed)
    model, tokenizer = load(model_path(), adapter_path=str(adapter))
    sampler = make_sampler(temp=0.0)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    summary_path = out / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    for alpha in alphas:
        name = run_name(layer, alpha, control, seed)
        file = out / f"{name}.jsonl"
        records = read_jsonl(file)
        done = {record["id"] for record in records}
        shifter = Shifter(mx.array(alpha * vector))
        with tapped(model.layers, {layer: shifter}), file.open("a") as handle:
            for source, plan, prompt in edited_prompts(run_dir, splits, data):
                if source["id"] in done:
                    continue
                tokens = tokenizer.encode(prompt)
                shifter.reset(positions(len(tokens), len(tokenizer.encode(prompt[:edit_start(prompt)])))[0])
                generated, _ = generate_text("tuned", model, tokenizer, prompt, max_tokens, sampler)
                record = {"id": source["id"], **plan, "continuation": generated,
                          "outcome": classify(plan["prefix"] + generated, plan),
                          "originally_correct": bool(source["check"]["correct"])}
                records.append(record)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
        summary[name] = tally(records)
        summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    pull = commands.add_parser("extract")
    pull.add_argument("--run", required=True, help="directory holding Plain's tuned.jsonl")
    pull.add_argument("--cf", required=True)
    pull.add_argument("--plain", required=True)
    pull.add_argument("--layers", type=int, nargs="+", required=True)
    pull.add_argument("--out", required=True)
    pull.add_argument("--splits", nargs="+", help="keep only these splits (needs --data)")
    pull.add_argument("--data", help="jsonl with id and split, e.g. dev_300.jsonl")
    push = commands.add_parser("run")
    push.add_argument("--run", required=True, help="directory holding Plain's tuned.jsonl")
    push.add_argument("--adapter", required=True)
    push.add_argument("--vectors", required=True)
    push.add_argument("--layer", type=int, required=True)
    push.add_argument("--alphas", type=float, nargs="+", default=[0.0, 1.0])
    push.add_argument("--max-tokens", type=int, default=512)
    push.add_argument("--control", action="store_true", help="random vector of the same norm")
    push.add_argument("--seed", type=int, default=0)
    push.add_argument("--out", required=True)
    push.add_argument("--splits", nargs="+", help="keep only these splits (needs --data)")
    push.add_argument("--data", help="jsonl with id and split, e.g. dev_300.jsonl")
    args = parser.parse_args()
    if args.command == "extract":
        extract(args.run, args.cf, args.plain, args.layers, args.out, args.splits, args.data)
    else:
        run(args.run, args.adapter, args.vectors, args.layer, args.alphas, args.out, args.max_tokens,
            args.control, args.seed, args.splits, args.data)
