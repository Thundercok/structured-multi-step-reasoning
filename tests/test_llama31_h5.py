"""Unit tests for H5 Llama-3.1 strict filtering, Holm reading rules, and analysis pipeline."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

MOD_PATH = Path(__file__).resolve().parents[1] / "audit" / "llama31_trace_source_20261127" / "hf_runner.py"
spec = importlib.util.spec_from_file_location("hf_runner", MOD_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_strict_trace_clean_rejects_calcless_and_decoupled_steps():
    q = "Natalia sold 48 clips in April and half as many in May. How many altogether?"
    good = (
        "<think>\n"
        "Step 1: May clips: 48/2 = 24.\n"
        "Calc: 48/2=24\n"
        "Step 2: Total: 48+24 = 72.\n"
        "Calc: 48+24=72\n"
        "</think>\n\nAnswer: 72"
    )
    assert mod.is_strict_trace_clean(good, q, "72") == (True, None)

    # Decoupled final step (the 8/229 confound in H3/H4)
    decoupled_last = (
        "<think>\n"
        "Step 1: May clips: 48/2 = 24.\n"
        "Calc: 48/2=24\n"
        "Step 2: Total is 48+24 = 72.\n"
        "</think>\n\nAnswer: 72"
    )
    ok, reason = mod.is_strict_trace_clean(decoupled_last, q, "72")
    assert not ok
    assert reason == "answer_not_from_last_calc"

    # Intermediate step without Calc (the 28/229 confound in H3/H4)
    calcless_mid = (
        "<think>\n"
        "Step 1: First note Natalia sold 48 clips in April.\n"
        "Step 2: May clips: 48/2 = 24.\n"
        "Calc: 48/2=24\n"
        "Step 3: Total: 48+24 = 72.\n"
        "Calc: 48+24=72\n"
        "</think>\n\nAnswer: 72"
    )
    ok2, reason2 = mod.is_strict_trace_clean(calcless_mid, q, "72")
    assert not ok2
    assert reason2 == "step_without_calc"


def test_strip_stop_tokens_trims_eot_and_trailing_pads():
    class DummyTok:
        eos_token = "<|end_of_text|>"
        pad_token = "<pad>"

    raw = "<think>\nStep 1: 2+2=4\nCalc: 2+2=4\n</think>\n\nAnswer: 4<|end_of_text|><pad><pad>"
    assert mod.strip_stop_tokens(raw, DummyTok()) == "<think>\nStep 1: 2+2=4\nCalc: 2+2=4\n</think>\n\nAnswer: 4"


def test_holm_reading_rules():
    assert mod.holm_reading_two_seeds(
        {"p": 0.01, "only_x": 20, "only_y": 4},
        {"p": 0.03, "only_x": 18, "only_y": 5},
    ) == "replicated_both_seeds"

    assert mod.holm_reading_two_seeds(
        {"p": 0.01, "only_x": 20, "only_y": 4},
        {"p": 0.12, "only_x": 14, "only_y": 7},
    ) == "supported_one_seed_holm"

    assert mod.holm_reading_two_seeds(
        {"p": 0.03, "only_x": 16, "only_y": 6},
        {"p": 0.04, "only_x": 15, "only_y": 6},
    ) == "not_distinguishable"

    assert mod.holm_reading_two_seeds(
        {"p": 0.005, "only_x": 3, "only_y": 19},
        {"p": 0.20, "only_x": 10, "only_y": 8},
    ) == "opposite_direction"


def test_end_to_end_analyze_synthetic_run(tmp_path: Path):
    qids = [f"q{i:03d}" for i in range(30)]
    for tag in ("self_s0", "human_s0", "self_s1", "human_s1"):
        is_self = tag.startswith("self")
        d = tmp_path / f"eval_{tag}"
        d.mkdir(parents=True)
        ev_rows, iv_rows = [], []
        for idx, qid in enumerate(qids):
            ev_rows.append({
                "id": qid, "question": "Q", "gold": "72", "output": "",
                "tokens": 40, "truncated": False,
                "check": {"format_valid": True, "correct": True},
            })
            # Make self follow on items 0..24, human derail after using edit on items 0..14
            if is_self or idx >= 15:
                cont = "Step 2: 48+30=78\nCalc: 48+30=78\n</think>\n\nAnswer: 78"
                outc = "follows"
            else:
                cont = "Step 2: 48+30=78\nCalc: 48+30=78\nStep 3: 78+10=88\nCalc: 78+10=88\n</think>\n\nAnswer: 88"
                outc = "other"
            iv_rows.append({
                "id": qid, "prefix": "<think>\nStep 1: ...\nCalc: 48/2=30\n",
                "old": 24.0, "new": 30.0, "expected": 78.0, "original": 72.0,
                "flags": [], "continuation": cont, "outcome": outc,
                "tokens": 20, "originally_correct": True,
            })
        mod.write_jsonl(d / "tuned.jsonl", ev_rows)
        mod.write_jsonl(d / "tuned_interventions.jsonl", iv_rows)

    res = mod.analyze_h5_run(tmp_path)
    assert res["H5_reading"] == "replicated_both_seeds"
    assert res["H5b_mechanism_B1"]["derail_holm_reading"] == "replicated_both_seeds"
    assert res["H5b_mechanism_B1"]["derail_diff_exceeds_bypass_both_seeds"] is True
    assert (tmp_path / "results.json").exists()


def test_tpu_static_greedy_and_padded_loss_match_exact_llama():
    import sys
    torch = pytest.importorskip("torch", reason="PyTorch is required for the optional Llama model parity test")
    pytest.importorskip("transformers", reason="Transformers is required for the optional Llama model parity test")

    sys.modules.setdefault("torchaudio", None)
    from transformers import LlamaConfig, LlamaForCausalLM

    tpu_path = Path(__file__).resolve().parents[1] / "audit" / "llama31_trace_source_20261127" / "tpu_runner.py"
    tspec = importlib.util.spec_from_file_location("tpu_runner", tpu_path)
    tmod = importlib.util.module_from_spec(tspec)
    tspec.loader.exec_module(tmod)

    torch.manual_seed(42)
    cfg = LlamaConfig(
        vocab_size=128,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=2,
        num_attention_heads=8,
        num_key_value_heads=4,
        pad_token_id=0,
        eos_token_id=2,
        _attn_implementation="eager",
    )
    model = LlamaForCausalLM(cfg).eval()

    class ToyTokenizer:
        pad_token_id = 0
        eos_token_id = 2
        eos_token = "<eos>"
        unk_token_id = 1

        def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
            return [int(x) for x in text.split()]

        def decode(self, ids: list[int], skip_special_tokens: bool = False, **_: object) -> str:
            return " ".join(str(i) for i in ids)

        def convert_tokens_to_ids(self, tok: str) -> int:
            return 1

    tok = ToyTokenizer()
    # Uneven prompt lengths (3, 7, 5) smaller than fixed_batch_size=4 to also test tail-batch padding
    prompts = ["10 11 12", "20 21 22 23 24 25 26", "30 31 32 33 34"]
    accel = {
        "is_xla": False, "dev": torch.device("cpu"), "n_dev": 1,
        "xm": None, "xs": None, "xr": None, "mesh": None, "dtype": torch.float32,
    }
    cache = tmod.FixedBufferCache(
        num_layers=2, batch_size=4, num_kv_heads=4, max_cache_len=64,
        head_dim=8, dtype=torch.float32, device=torch.device("cpu"),
    )
    static_outs = tmod.static_greedy_decode_batch(
        model, tok, prompts, max_new_tokens=10, accel=accel, cache=cache,
        fixed_batch_size=4, prompt_pad_len=16,
    )

    # Compare each prompt individually against unpadded autoregressive greedy reference
    for p, (got_str, _) in zip(prompts, static_outs):
        ids = tok.encode(p)
        cur = torch.tensor([ids], dtype=torch.long)
        ref_gen = []
        with torch.no_grad():
            for _ in range(10):
                logits = model(input_ids=cur, use_cache=False).logits[:, -1, :]
                nxt = int(torch.argmax(logits, dim=-1).item())
                if nxt == tok.eos_token_id:
                    break
                ref_gen.append(nxt)
                cur = torch.cat([cur, torch.tensor([[nxt]], dtype=torch.long)], dim=1)
        assert got_str == tok.decode(ref_gen)

    # Verify right-padded [1, 32] causal LM loss & gradients match unpadded [1, 9] to 1e-6
    seq = [5, 19, 23, 41, 8, 12, 77, 34, 9]
    model_unpad = LlamaForCausalLM(cfg)
    model_pad = LlamaForCausalLM(cfg)
    model_pad.load_state_dict(model_unpad.state_dict())

    u_inp = torch.tensor([seq], dtype=torch.long)
    u_loss = tmod.causal_lm_loss_fp32(model_unpad(input_ids=u_inp, use_cache=False).logits, u_inp)
    u_loss.backward()

    p_inp, p_lbl, p_m4d, p_pos = tmod.padded_causal_lm_step_tensors(
        seq, max_seq_len=32, pad_id=0, dtype=torch.float32, dev=torch.device("cpu")
    )
    p_loss = tmod.causal_lm_loss_fp32(
        model_pad(input_ids=p_inp, attention_mask=p_m4d, position_ids=p_pos, use_cache=False).logits, p_lbl
    )
    p_loss.backward()

    assert torch.allclose(u_loss, p_loss, atol=1e-6)
    for (n1, p1), (n2, p2) in zip(model_unpad.named_parameters(), model_pad.named_parameters()):
        assert n1 == n2
        assert torch.allclose(p1.grad, p2.grad, atol=1e-6), f"Grad mismatch on {n1}"


def test_eval_loop_progress_prints_reference_only_their_own_lists():
    """Regression: a progress print in the clean loop once referenced `planned_todo` (UnboundLocalError on Kaggle)."""
    import ast

    tree = ast.parse(MOD_PATH.read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "cmd_eval_and_intervene")
    src = ast.get_source_segment(MOD_PATH.read_text(), fn)
    clean_part, iv_part = src.split("# 2. Deterministic interventions")
    assert "planned_todo" not in clean_part
    assert "{dt}" not in iv_part


def test_isolated_bundle_has_no_missing_module_imports(tmp_path: Path):
    import subprocess
    import sys
    import zipfile
    holdout = Path(__file__).resolve().parents[1] / "data" / "gsm_plus_v1" / "holdout_819.jsonl"
    if not holdout.is_file():
        pytest.skip("The GSM-Plus holdout is intentionally excluded from Git; provide it locally to run this bundle integration test")
    from audit.llama31_trace_source_20261127.make_kaggle_bundle import build_zip

    zpath = tmp_path / "bundle.zip"
    build_zip(zpath)
    unpack = tmp_path / "unpacked"
    with zipfile.ZipFile(zpath) as zf:
        zf.extractall(unpack)

    code = (
        "import sys; "
        f"sys.path = [{str(unpack)!r}] + [p for p in sys.path if 'structured-multi-step-reasoning' not in p]; "
        "from structured_llm.trace import check; "
        "from structured_llm.counterfactual import plan_intervention; "
        "from structured_llm.intervene import classify; "
        "import audit.llama31_trace_source_20261127.hf_runner as hr; "
        "sc = check('<think>\\nStep 1: 2x=4\\nCalc: 2x=4\\n</think>\\n\\nAnswer: 2', 'Solve 2x=4', '2'); "
        "assert 'format_valid' in sc; "
        "print('ISOLATED_BUNDLE_OK')"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "ISOLATED_BUNDLE_OK" in res.stdout


