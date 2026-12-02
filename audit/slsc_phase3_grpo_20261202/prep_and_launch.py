"""Build & launch Phase 3 SLSC-GRPO on Kaggle 2xT4 (Qwen/Qwen3-8B fp16).

Usage:
  .venv/bin/python audit/slsc_phase3_grpo_20261202/prep_and_launch.py build
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase3_grpo_20261202/prep_and_launch.py push
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase3_grpo_20261202/prep_and_launch.py status
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase3_grpo_20261202/prep_and_launch.py pull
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

BUNDLE_ZIP = ROOT / "dist" / "kaggle_slsc_phase3_grpo_bundle.zip"
DATASET_SLUG = "slsc-phase3-grpo-bundle"
KERNEL_TITLE = "slsc phase3 grpo qwen3"
KERNEL_SLUG = "slsc-phase3-grpo-qwen3"
MODEL_ID = "Qwen/Qwen3-8B"
ACC = "NvidiaTeslaT4"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text)
    return _sha256_bytes(text.encode())


def build_bundle() -> Path:
    from slsc.gate71_pilot import EXPECTED_FANTOM_SHA, load_pilot_items

    fantom_path = ROOT / "data" / "fantom" / "fantom_v1.json"
    assert hashlib.sha256(fantom_path.read_bytes()).hexdigest() == EXPECTED_FANTOM_SHA
    rows = json.loads(fantom_path.read_text())

    unique_cids: list[int] = []
    seen: set[int] = set()
    for r in rows:
        cid = r["conv_id"]
        if cid not in seen:
            seen.add(cid)
            unique_cids.append(cid)

    train_cids = set(unique_cids[:130])
    test_cids = set(unique_cids[130:])
    assert not (train_cids & test_cids)

    train_items = [r for r in rows if r["conv_id"] in train_cids]
    test_items = load_pilot_items(fantom_path, limit=200, offset=130)
    assert len(train_items) == 441, f"Expected 441 train items, got {len(train_items)}"
    assert len(test_items) == 123, f"Expected 123 sealed test items, got {len(test_items)}"
    assert {it["conv_id"] for it in test_items} == test_cids

    # Also copy Phase 2's pre-evaluated `base` parses so we don't waste 15 min re-running Base!
    base_parses_src = ROOT / "audit" / "slsc_phase2_star_20261202" / "run_slsc_p2" / "eval_base" / "parses.jsonl"

    BUNDLE_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        run_stage = stage / "run_slsc_p3"
        tr_sha = _write_jsonl(run_stage / "data" / "train_441.jsonl", train_items)
        te_sha = _write_jsonl(run_stage / "data" / "test_123.jsonl", test_items)
        if base_parses_src.exists():
            (run_stage / "eval_base").mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_parses_src, run_stage / "eval_base" / "parses.jsonl")

        (run_stage / "manifest.json").write_text(json.dumps({
            "fantom_v1_sha256": EXPECTED_FANTOM_SHA,
            "n_train_items": len(train_items),
            "n_train_conv_ids": len(train_cids),
            "train_sha256": tr_sha,
            "n_sealed_test": len(test_items),
            "test_sha256": te_sha,
            "overlap_conv_ids": 0,
            "reused_phase2_base_eval": base_parses_src.exists(),
        }, indent=2) + "\n")

        slsc_dst = stage / "slsc"
        slsc_dst.mkdir(parents=True, exist_ok=True)
        for fname in (
            "__init__.py", "runtime.py", "gate71_pilot.py",
            "phase2_kaggle_runner.py", "phase3_grpo_runner.py", "phase3_grpo_prereg.md",
        ):
            shutil.copy2(ROOT / "slsc" / fname, slsc_dst / fname)

        with zipfile.ZipFile(BUNDLE_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(stage))

    print(f"Built {BUNDLE_ZIP} ({BUNDLE_ZIP.stat().st_size / 1024:.1f} KB) | train={len(train_items)} | test={len(test_items)} sealed | base_cached={base_parses_src.exists()}")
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
                    "WORK = Path('/kaggle/working/slsc_p3_workspace')\n",
                    "WORK.mkdir(parents=True, exist_ok=True)\n",
                    "matches = glob.glob('/kaggle/input/**/manifest.json', recursive=True)\n",
                    "if matches:\n",
                    "    BROOT = Path(matches[0]).resolve().parents[1]\n",
                    "    for sub in ('slsc', 'run_slsc_p3'):\n",
                    "        src_sub = BROOT / sub\n",
                    "        dst = WORK / sub\n",
                    "        if src_sub.exists() and not dst.exists():\n",
                    "            shutil.copytree(src_sub, dst)\n",
                    "else:\n",
                    "    zips = glob.glob('/kaggle/input/**/*bundle*.zip', recursive=True)\n",
                    "    assert zips\n",
                    "    with zipfile.ZipFile(zips[0]) as zf:\n",
                    "        zf.extractall(WORK)\n",
                    "RUN = WORK / 'run_slsc_p3'\n",
                    "ENV = {**os.environ, 'PYTHONPATH': str(WORK)}\n",
                    f"MODEL_ID = {MODEL_ID!r}\n",
                    "def run_p3(*args: str) -> None:\n",
                    "    cmd = [sys.executable, '-u', '-m', 'slsc.phase3_grpo_runner', *args]\n",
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
                    "    run_p3('train', '--run', str(RUN), '--seed', seed, '--model', MODEL_ID)\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "try:\n",
                    "    run_p3('eval', '--run', str(RUN), '--tag', 'base', '--model', MODEL_ID)\n",
                    "    for seed in ('0', '1'):\n",
                    "        adp = str(RUN / f'adapters/grpo_s{seed}')\n",
                    "        run_p3('eval', '--run', str(RUN), '--tag', f'grpo_s{seed}', '--adapter', adp, '--model', MODEL_ID)\n",
                    "    run_p3('analyze', '--run', str(RUN))\n",
                    "finally:\n",
                    "    shutil.make_archive('/kaggle/working/results_slsc_p3', 'zip', RUN)\n",
                    "    print('Saved /kaggle/working/results_slsc_p3.zip')\n",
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
            api.dataset_create_version(str(stage), version_notes="Update SLSC Phase 3 GRPO bundle", quiet=False, dir_mode="zip")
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
        nb_name = "slsc_phase3_grpo.ipynb"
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
    zpath = out_dir / "results_slsc_p3.zip"
    if zpath.exists():
        run_dst = HERE / "run_slsc_p3"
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
