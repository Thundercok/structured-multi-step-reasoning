"""Build & launch H6: 194-pair strict Calc-clean ablation on Qwen/Qwen3-8B (fp16, 2xT4).

Usage:
  .venv/bin/python audit/qwen3_strict_ablation_20261201/prep_and_launch.py build
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/qwen3_strict_ablation_20261201/prep_and_launch.py push
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/qwen3_strict_ablation_20261201/prep_and_launch.py status
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/qwen3_strict_ablation_20261201/prep_and_launch.py pull
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BUNDLE_ZIP = ROOT / "dist" / "kaggle_qwen3_strict_ablation_bundle.zip"
DATASET_SLUG = "qwen3-strict-ablation-bundle"
KERNEL_TITLE = "qwen3 strict ablation h6"
KERNEL_SLUG = "qwen3-strict-ablation-h6"
MODEL_ID = "Qwen/Qwen3-8B"
ACC = "NvidiaTeslaT4"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text)
    return _sha256_bytes(text.encode())


def _split_q_a(chatml: str) -> tuple[str, str]:
    u = chatml.split("<|im_start|>user\n", 1)[1].split("<|im_end|>", 1)[0]
    a = chatml.split("<|im_start|>assistant\n", 1)[1].split("<|im_end|>", 1)[0]
    return u, a


def build_bundle() -> Path:
    from audit.llama31_trace_source_20261127.hf_runner import (
        EXPECTED_HOLDOUT_SHA,
        is_strict_trace_clean,
        read_jsonl,
        sha256_file,
    )

    self_src = read_jsonl(ROOT / "audit" / "trace_source_20261117" / "data" / "self" / "train.jsonl")
    human_src = read_jsonl(ROOT / "audit" / "trace_source_20261117" / "data" / "human" / "train.jsonl")
    assert len(self_src) == len(human_src) == 229

    kept_self, kept_human = [], []
    for idx, (s, h) in enumerate(zip(self_src, human_src)):
        qu, sa = _split_q_a(s["text"])
        qh, ha = _split_q_a(h["text"])
        assert qu == qh
        if is_strict_trace_clean(sa, qu)[0] and is_strict_trace_clean(ha, qh)[0]:
            kept_self.append({"id": f"pair_{idx:03d}", "question": qu, "trace": sa, "text": s["text"]})
            kept_human.append({"id": f"pair_{idx:03d}", "question": qh, "trace": ha, "text": h["text"]})

    assert len(kept_self) == 194, f"Expected 194 strict pairs, got {len(kept_self)}"

    holdout_path = ROOT / "data" / "gsm_plus_v1" / "holdout_819.jsonl"
    assert sha256_file(holdout_path) == EXPECTED_HOLDOUT_SHA
    eval_319 = read_jsonl(holdout_path)[500:]
    assert len(eval_319) == 319

    BUNDLE_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)

        # Bundle eval_319.jsonl under eval_500.jsonl name expected by hf_runner.py (with exact manifest SHA)
        eval_sha = _write_jsonl(stage / "bundle" / "eval_500.jsonl", eval_319)
        (stage / "bundle" / "bundle_manifest.json").write_text(json.dumps({
            "holdout_819_sha256": EXPECTED_HOLDOUT_SHA,
            "eval_slice": "holdout_819[500:819]",
            "eval_500_count": len(eval_319),
            "eval_500_sha256": eval_sha,
        }, indent=2) + "\n")

        run_stage = stage / "run_qwen3_h6"
        s_sha = _write_jsonl(run_stage / "data" / "self" / "train.jsonl", kept_self)
        h_sha = _write_jsonl(run_stage / "data" / "human" / "train.jsonl", kept_human)
        (run_stage / "check.json").write_text(json.dumps({
            "model": MODEL_ID,
            "source_pairs": "audit/trace_source_20261117/data/{self,human}/train.jsonl",
            "n_scanned": 229,
            "kept": len(kept_self),
            "dropped_total": 229 - len(kept_self),
            "self_train_sha256": s_sha,
            "human_train_sha256": h_sha,
            "problems": [],
        }, indent=2) + "\n")

        pkg_dst = stage / "structured_llm"
        pkg_dst.mkdir(parents=True, exist_ok=True)
        for mod_name in (
            "__init__.py", "analyze.py", "counterfactual.py", "evaluate.py",
            "gsm8k.py", "intervene.py", "math_check.py", "math_convert.py",
            "math_data.py", "pal.py", "self_traces.py", "trace.py", "trace_mix.py",
        ):
            shutil.copy2(ROOT / "structured_llm" / mod_name, pkg_dst / mod_name)

        r_dst = stage / "audit" / "llama31_trace_source_20261127"
        r_dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "audit" / "llama31_trace_source_20261127" / "hf_runner.py", r_dst / "hf_runner.py")

        d_dst = stage / "docs"
        d_dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "docs" / "qwen3_strict_ablation_prereg.md", d_dst / "qwen3_strict_ablation_prereg.md")

        with zipfile.ZipFile(BUNDLE_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(stage))

    print(f"Built {BUNDLE_ZIP} ({BUNDLE_ZIP.stat().st_size / 1024:.1f} KB) | kept={len(kept_self)} pairs | eval={len(eval_319)} fresh items")
    return BUNDLE_ZIP


def _make_notebook(dst: Path) -> None:
    nb = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import glob, os, shutil, subprocess, sys, zipfile\n",
                    "from pathlib import Path\n",
                    "for pkg in ('accelerate', 'peft'):\n",
                    "    try:\n",
                    "        __import__(pkg)\n",
                    "    except ImportError:\n",
                    "        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', pkg])\n",
                    "subprocess.call([sys.executable, '-m', 'pip', 'uninstall', '-y', '-q', 'torchao'])\n",
                    "import torch\n",
                    "print('PyTorch:', torch.__version__, '| CUDA GPUs:', torch.cuda.device_count())\n",
                    "assert torch.cuda.device_count() >= 1\n",
                    "WORK = Path('/kaggle/working/h6_workspace')\n",
                    "WORK.mkdir(parents=True, exist_ok=True)\n",
                    "matches = glob.glob('/kaggle/input/**/bundle_manifest.json', recursive=True)\n",
                    "if matches:\n",
                    "    BROOT = Path(matches[0]).resolve().parents[1]\n",
                    "    for sub in ('structured_llm', 'audit', 'docs', 'bundle', 'run_qwen3_h6'):\n",
                    "        src_sub = BROOT / sub\n",
                    "        dst = WORK / sub\n",
                    "        if src_sub.exists() and not dst.exists():\n",
                    "            shutil.copytree(src_sub, dst)\n",
                    "else:\n",
                    "    zips = glob.glob('/kaggle/input/**/*bundle*.zip', recursive=True)\n",
                    "    assert zips\n",
                    "    with zipfile.ZipFile(zips[0]) as zf:\n",
                    "        zf.extractall(WORK)\n",
                    "RUN = WORK / 'run_qwen3_h6'\n",
                    "ENV = {**os.environ, 'PYTHONPATH': str(WORK)}\n",
                    f"MODEL_ID = {MODEL_ID!r}\n",
                    "def run_runner(*args: str) -> None:\n",
                    "    cmd = [sys.executable, '-u', str(WORK / 'audit/llama31_trace_source_20261127/hf_runner.py'), *args]\n",
                    "    subprocess.run(cmd, env=ENV, check=True)\n",
                    "print('Ready:', WORK, '| Model:', MODEL_ID)\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "for seed in ('0', '1'):\n",
                    "    for src in ('self', 'human'):\n",
                    "        run_runner('train', '--run', str(RUN), '--seed', seed, '--src', src, '--model', MODEL_ID)\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "try:\n",
                    "    for seed in ('0', '1'):\n",
                    "        for src in ('self', 'human'):\n",
                    "            adp = str(RUN / f'adapters/trace_{src}_200_s{seed}')\n",
                    "            run_runner('eval', '--bundle', str(WORK / 'bundle'), '--run', str(RUN), '--tag', f'{src}_s{seed}', '--mode', 'tuned', '--adapter', adp, '--model', MODEL_ID)\n",
                    "    run_runner('analyze', '--run', str(RUN))\n",
                    "finally:\n",
                    "    shutil.make_archive('/kaggle/working/results_qwen3_h6', 'zip', RUN)\n",
                    "    print('Saved /kaggle/working/results_qwen3_h6.zip')\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.10.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    dst.write_text(json.dumps(nb, indent=1) + "\n")


def _get_api():
    import dotenv
    from kaggle.api.kaggle_api_extended import KaggleApi

    dotenv.load_dotenv(Path.home() / ".env")
    api = KaggleApi()
    api.authenticate()
    user = api.get_config_value(api.CONFIG_NAME_USER)
    assert user
    return api, user


def cmd_push() -> None:
    assert BUNDLE_ZIP.exists(), f"Run build first: {BUNDLE_ZIP}"
    api, user = _get_api()
    ds_ref = f"{user}/{DATASET_SLUG}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copy2(BUNDLE_ZIP, stage / BUNDLE_ZIP.name)
        (stage / "dataset-metadata.json").write_text(json.dumps({
            "title": DATASET_SLUG, "id": ds_ref, "licenses": [{"name": "CC0-1.0"}],
        }, indent=2) + "\n")
        try:
            exists = bool(api.dataset_status(ds_ref))
        except Exception:
            exists = False
        if exists:
            api.dataset_create_version(str(stage), version_notes="Update H6 bundle", quiet=False, dir_mode="zip")
        else:
            api.dataset_create_new(str(stage), public=False, quiet=False, dir_mode="zip")
    for _ in range(24):
        try:
            if api.dataset_status(ds_ref) == "ready":
                break
        except Exception:
            pass
        time.sleep(5)

    kref = f"{user}/{KERNEL_SLUG}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        nb_name = "qwen3_h6.ipynb"
        _make_notebook(stage / nb_name)
        (stage / "kernel-metadata.json").write_text(json.dumps({
            "id": kref, "title": KERNEL_TITLE, "code_file": nb_name,
            "language": "python", "kernel_type": "notebook", "is_private": True,
            "enable_gpu": True, "enable_tpu": False, "enable_internet": True,
            "machine_shape": ACC, "dataset_sources": [ds_ref],
            "competition_sources": [], "kernel_sources": [], "model_sources": [],
        }, indent=2) + "\n")
        resp = api.kernels_push(str(stage), acc=ACC)
        print(f"Pushed {kref} on {ACC} -> url={getattr(resp, 'url', kref)} | error={getattr(resp, 'error', None)}")
        if getattr(resp, "error", None):
            raise SystemExit(str(resp.error))


def cmd_status() -> None:
    api, user = _get_api()
    kref = f"{user}/{KERNEL_SLUG}"
    st = api.kernels_status(kref)
    print(f"Kernel: {kref} | Status: {st.status} | FailureMessage: {st.failure_message}")


def cmd_pull() -> None:
    api, user = _get_api()
    kref = f"{user}/{KERNEL_SLUG}"
    out_dir = HERE / "kaggle_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    files, _ = api.kernels_output(kref, path=str(out_dir), force=True, quiet=False)
    print("Downloaded:", len(files), "files")
    zpath = out_dir / "results_qwen3_h6.zip"
    if zpath.exists():
        run_dst = HERE / "run_qwen3_h6"
        run_dst.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(run_dst)
        print("Extracted to", run_dst)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cmd", choices=["build", "push", "status", "pull"])
    args = p.parse_args()
    if args.cmd == "build":
        build_bundle()
    elif args.cmd == "push":
        cmd_push()
    elif args.cmd == "status":
        cmd_status()
    elif args.cmd == "pull":
        cmd_pull()


if __name__ == "__main__":
    main()
