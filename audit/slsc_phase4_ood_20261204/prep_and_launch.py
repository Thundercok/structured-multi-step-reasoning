"""Package and launch SLSC Phase 4 (Zero-Shot OOD OpenToM N=500) on Kaggle TPU v5e-8 (bf16).

Usage:
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase4_ood_20261204/prep_and_launch.py push
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase4_ood_20261204/prep_and_launch.py status
  /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 audit/slsc_phase4_ood_20261204/prep_and_launch.py pull
"""
from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = Path(__file__).resolve().parent
KERNEL_TITLE = "slsc phase4 ood opentom"
KERNEL_SLUG = "slsc-phase4-ood-opentom"
ACC = "TpuV5E8"


def _get_api():
    load_dotenv(REPO_ROOT / ".env")
    load_dotenv(Path.home() / ".env")
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    user = api.get_config_value(api.CONFIG_NAME_USER)
    assert user, "Kaggle username not found in config"
    return api, user


def _encode_slsc_bundle() -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fn in ("__init__.py", "runtime.py", "phase4_ood_runner.py", "phase4_ood_prereg.md"):
            zf.write(REPO_ROOT / "slsc" / fn, f"slsc/{fn}")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _make_notebook(dst: Path) -> None:
    b64 = _encode_slsc_bundle()
    nb = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import base64, io, os, subprocess, sys, urllib.request, zipfile\n",
                    "from pathlib import Path\n",
                    "\n",
                    "os.environ['PJRT_DEVICE'] = 'TPU'\n",
                    "sys.modules.setdefault('torchaudio', None)\n",
                    "\n",
                    "# Ensure transformers supports Qwen3 + install accelerate/peft without touching torch/torch_xla\n",
                    "try:\n",
                    "    from transformers import Qwen3ForCausalLM  # noqa: F401\n",
                    "except Exception:\n",
                    "    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', '--upgrade', 'transformers>=4.51.0'])\n",
                    "for pkg in ('accelerate', 'peft'):\n",
                    "    try:\n",
                    "        __import__(pkg)\n",
                    "    except ImportError:\n",
                    "        subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--no-deps', pkg])\n",
                    "\n",
                    "import torch, transformers, peft, torch_xla, torch_xla.runtime as xr\n",
                    "print('torch', torch.__version__, '| torch_xla', torch_xla.__version__,\n",
                    "      '| transformers', transformers.__version__, '| peft', peft.__version__, flush=True)\n",
                    "print('TPU devices:', xr.global_runtime_device_count(), flush=True)\n",
                    "\n",
                    "WORK = Path('/kaggle/working/slsc_p4_workspace')\n",
                    "WORK.mkdir(parents=True, exist_ok=True)\n",
                    "os.chdir(WORK)\n",
                    "\n",
                    "# Unpack embedded slsc module\n",
                    f"BUNDLE_B64 = {b64!r}\n",
                    "with zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE_B64))) as zf:\n",
                    "    zf.extractall(WORK)\n",
                    "print('Unpacked slsc:', sorted(p.name for p in (WORK / 'slsc').glob('*')), flush=True)\n",
                    "\n",
                    "# Locate Phase 3b adapters from kernel_sources\n",
                    "p3b_roots = list(Path('/kaggle/input').rglob('dapo_s0'))\n",
                    "if not p3b_roots:\n",
                    "    for z in Path('/kaggle/input').rglob('results_slsc_p3b.zip'):\n",
                    "        with zipfile.ZipFile(z) as zf:\n",
                    "            zf.extractall(WORK / 'p3b_unzipped')\n",
                    "    p3b_roots = list((WORK / 'p3b_unzipped').rglob('dapo_s0'))\n",
                    "assert p3b_roots, f'dapo_s0 adapter not found under /kaggle/input: {list(Path(\"/kaggle/input\").glob(\"*\"))}'\n",
                    "ADAPTERS_ROOT = p3b_roots[0].parent\n",
                    "print('Found Phase 3b adapters at:', ADAPTERS_ROOT, flush=True)\n",
                    "\n",
                    "# Pre-download Qwen/Qwen3-8B once to local disk\n",
                    "from huggingface_hub import snapshot_download\n",
                    "MODEL_DIR = snapshot_download('Qwen/Qwen3-8B', allow_patterns=['*.json', '*.safetensors', 'tokenizer*', 'vocab*', 'merges*'])\n",
                    "print('Model snapshot:', MODEL_DIR, flush=True)\n",
                    "\n",
                    "# Download official SeacowX/OpenToM opentom.json\n",
                    "OPENTOM = WORK / 'opentom.json'\n",
                    "if not OPENTOM.is_file():\n",
                    "    urllib.request.urlretrieve(\n",
                    "        'https://huggingface.co/datasets/SeacowX/OpenToM/resolve/main/opentom.json',\n",
                    "        OPENTOM,\n",
                    "    )\n",
                    "print('OpenToM ready:', OPENTOM.stat().st_size, 'bytes', flush=True)\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "OUT_DIR = WORK / 'run_slsc_p4'\n",
                    "env = dict(os.environ, PYTHONPATH=str(WORK), PJRT_DEVICE='TPU', HF_HUB_OFFLINE='1')\n",
                    "try:\n",
                    "    subprocess.run([\n",
                    "        sys.executable, '-u', '-m', 'slsc.phase4_ood_runner',\n",
                    "        '--opentom', str(OPENTOM),\n",
                    "        '--adapters-root', str(ADAPTERS_ROOT),\n",
                    "        '--out-dir', str(OUT_DIR),\n",
                    "        '--model', str(MODEL_DIR),\n",
                    "        '--backend', 'tpu',\n",
                    "        '--batch-size', '16',\n",
                    "        '--limit', '500',\n",
                    "    ], env=env, check=True)\n",
                    "finally:\n",
                    "    zip_out = Path('/kaggle/working/results_slsc_p4.zip')\n",
                    "    if OUT_DIR.exists():\n",
                    "        with zipfile.ZipFile(zip_out, 'w', zipfile.ZIP_DEFLATED) as zf:\n",
                    "            for p in OUT_DIR.rglob('*'):\n",
                    "                if p.is_file():\n",
                    "                    zf.write(p, p.relative_to(WORK))\n",
                    "        print('Packaged:', zip_out, zip_out.stat().st_size, 'bytes', flush=True)\n",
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
    dst.write_text(json.dumps(nb, indent=1) + "\n", encoding="utf-8")


def cmd_push() -> None:
    api, user = _get_api()
    kref = f"{user}/{KERNEL_SLUG}"
    p3b_ref = f"{user}/slsc-phase3b-dapo-qwen3"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        nb_name = "slsc_phase4_ood_opentom.ipynb"
        _make_notebook(stage / nb_name)
        meta = {
            "id": kref,
            "title": KERNEL_TITLE,
            "code_file": nb_name,
            "language": "python",
            "kernel_type": "notebook",
            "is_private": True,
            "enable_gpu": False,
            "enable_tpu": True,
            "enable_internet": True,
            "machine_shape": ACC,
            "dataset_sources": [],
            "competition_sources": [],
            "kernel_sources": [p3b_ref],
            "model_sources": [],
        }
        (stage / "kernel-metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        resp = api.kernels_push(str(stage), acc=ACC)
        print(f"Pushed {kref} on {ACC} -> url={getattr(resp, 'url', kref)} | error={getattr(resp, 'error', None)}")
        if getattr(resp, "error", None):
            raise SystemExit(str(resp.error))


def cmd_status() -> None:
    api, user = _get_api()
    kref = f"{user}/{KERNEL_SLUG}"
    st = api.kernels_status(kref)
    print(f"Kernel: {kref} | Status: {st.status} | FailureMessage: {st.failure_message or ''}")


def cmd_pull() -> None:
    api, user = _get_api()
    kref = f"{user}/{KERNEL_SLUG}"
    out = AUDIT_DIR / "kaggle_output"
    out.mkdir(parents=True, exist_ok=True)
    files, _ = api.kernels_output(kref, path=str(out), force=True, quiet=False)
    print("Downloaded:", len(files), "files")
    z = out / "results_slsc_p4.zip"
    if z.is_file():
        with zipfile.ZipFile(z) as zf:
            zf.extractall(AUDIT_DIR)
        print(f"Extracted results to {AUDIT_DIR / 'run_slsc_p4'}")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "push":
        cmd_push()
    elif action == "pull":
        cmd_pull()
    else:
        cmd_status()
