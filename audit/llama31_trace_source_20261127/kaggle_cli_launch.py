"""100% IDE/CLI launcher for H5 Kaggle TPU v5e-8 (`TpuV5E8`) replication.

Usage (with /Library/Frameworks/Python.framework/Versions/3.12/bin/python3):
  python3 audit/llama31_trace_source_20261127/kaggle_cli_launch.py push --smoke   (TPU v5e-8 by default; --acc NvidiaTeslaT4 for the old GPU notebook)
  python3 audit/llama31_trace_source_20261127/kaggle_cli_launch.py push
  python3 audit/llama31_trace_source_20261127/kaggle_cli_launch.py status [--smoke]
  python3 audit/llama31_trace_source_20261127/kaggle_cli_launch.py logs [--smoke]
  python3 audit/llama31_trace_source_20261127/kaggle_cli_launch.py pull [--smoke]
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

import dotenv
from kaggle.api.kaggle_api_extended import KaggleApi
from requests.exceptions import HTTPError

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BUNDLE_ZIP = ROOT / "dist" / "kaggle_llama31_h5_bundle.zip"
NOTEBOOK = HERE / "kaggle_llama31_h5.ipynb"  # 2xT4 run (failed at train, kept as evidence)
TPU_NOTEBOOK = HERE / "kaggle_llama31_h5_tpu.ipynb"

DATASET_SLUG_NAME = "llama31-h5-bundle"
FULL_TITLE = "llama31 h5 replication"
FULL_SLUG = "llama31-h5-replication"
SMOKE_TITLE = "llama31 h5 tpu smoke"
SMOKE_SLUG = "llama31-h5-tpu-smoke"
KAGGLE_MODEL_VERSION = "metaresearch/llama-3.1/transformers/8b-instruct/2"
ACCELERATOR_DEFAULT = "TpuV5E8"


def get_api() -> tuple[KaggleApi, str]:
    dotenv.load_dotenv(Path.home() / ".env")
    api = KaggleApi()
    api.authenticate()
    user = api.get_config_value(api.CONFIG_NAME_USER)
    if not user:
        raise SystemExit("Authenticated to Kaggle, but username could not be resolved.")
    return api, user


def ensure_dataset(api: KaggleApi, user: str) -> str:
    if not BUNDLE_ZIP.exists():
        raise SystemExit(f"Missing {BUNDLE_ZIP}; run make_kaggle_bundle.py first.")
    ds_ref = f"{user}/{DATASET_SLUG_NAME}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copy2(BUNDLE_ZIP, stage / BUNDLE_ZIP.name)
        meta = {
            "title": DATASET_SLUG_NAME,
            "id": ds_ref,
            "licenses": [{"name": "CC0-1.0"}],
        }
        (stage / "dataset-metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
        exists = False
        try:
            st = api.dataset_status(ds_ref)
            exists = bool(st)
        except Exception:
            exists = False

        if exists:
            print(f"Updating existing private dataset {ds_ref}...")
            api.dataset_create_version(str(stage), version_notes="Sync H5 TPU bundle", quiet=False, dir_mode="zip")
        else:
            print(f"Creating private dataset {ds_ref}...")
            api.dataset_create_new(str(stage), public=False, quiet=False, dir_mode="zip")

    for _ in range(24):
        try:
            st = api.dataset_status(ds_ref)
            if st == "ready":
                print(f"Dataset {ds_ref} is ready.")
                return ds_ref
        except Exception:
            pass
        time.sleep(5)
    print(f"Dataset {ds_ref} still processing; proceeding to kernel push.")
    return ds_ref


def resolve_llama_model_source(api: KaggleApi) -> list[str]:
    try:
        api.model_instance_version_files(KAGGLE_MODEL_VERSION)
        print(f"Verified Kaggle Model access: {KAGGLE_MODEL_VERSION}")
        return [KAGGLE_MODEL_VERSION]
    except HTTPError as e:
        code = e.response.status_code if e.response is not None else None
        if code == 403:
            raise SystemExit(
                f"Kaggle returned 403 Forbidden for {KAGGLE_MODEL_VERSION}.\n"
                "Click 'Request Access / Agree' once at: https://www.kaggle.com/models/metaresearch/llama-3.1\n"
                "(instant auto-approval on Kaggle), then re-run `push`."
            ) from e
        raise


def _build_smoke_notebook(dst: Path) -> None:
    nb = json.loads(TPU_NOTEBOOK.read_text())
    smoke_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [
            "# Synthetic TPU XLA SPMD smoke check (zero GSM8K/GSM-Plus data touched)\n",
            "run_runner('smoke', '--model', MODEL_ID)",
        ],
    }
    nb["cells"] = [nb["cells"][0], nb["cells"][1], smoke_cell]
    dst.write_text(json.dumps(nb, indent=1) + "\n")


def cmd_push(smoke: bool = False, acc: str = ACCELERATOR_DEFAULT, no_model_source: bool = True, no_run: bool = False) -> None:
    api, user = get_api()
    ds_ref = ensure_dataset(api, user)
    model_sources = [] if no_model_source else resolve_llama_model_source(api)
    slug = SMOKE_SLUG if smoke else FULL_SLUG
    title = SMOKE_TITLE if smoke else FULL_TITLE
    kernel_ref = f"{user}/{slug}"
    is_tpu = acc.lower().startswith("tpu")

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        if smoke and not is_tpu:
            raise SystemExit("The smoke notebook checks the TPU runner; use a TPU accelerator.")
        full_nb = TPU_NOTEBOOK if is_tpu else NOTEBOOK
        nb_name = "smoke.ipynb" if smoke else full_nb.name
        if smoke:
            _build_smoke_notebook(stage / nb_name)
        else:
            shutil.copy2(full_nb, stage / nb_name)

        kmeta = {
            "id": kernel_ref,
            "title": title,
            "code_file": nb_name,
            "language": "python",
            "kernel_type": "notebook",
            "is_private": True,
            "enable_gpu": not is_tpu,
            "enable_tpu": is_tpu,
            "enable_internet": True,
            "machine_shape": acc,
            "dataset_sources": [ds_ref],
            "competition_sources": [],
            "kernel_sources": [],
            "model_sources": model_sources,
        }
        (stage / "kernel-metadata.json").write_text(json.dumps(kmeta, indent=2) + "\n")
        resp = api.kernels_push(str(stage), acc=acc, no_run=no_run)
        err = getattr(resp, "error", None)
        print(f"Pushed {kernel_ref} on {acc} -> url={getattr(resp, 'url', kernel_ref)} | error={err}")
        if err:
            raise SystemExit(f"Kaggle push error: {err}")


def cmd_status(smoke: bool = False) -> None:
    api, user = get_api()
    kernel_ref = f"{user}/{SMOKE_SLUG if smoke else FULL_SLUG}"
    st = api.kernels_status(kernel_ref)
    print(f"Kernel: {kernel_ref} | Status: {st.status} | FailureMessage: {st.failure_message}")


def cmd_logs(smoke: bool = False) -> None:
    api, user = get_api()
    kernel_ref = f"{user}/{SMOKE_SLUG if smoke else FULL_SLUG}"
    txt = api.kernels_logs(kernel_ref)
    print(txt[-6000:] if txt else "(empty log)")


def cmd_pull(smoke: bool = False) -> None:
    api, user = get_api()
    slug = SMOKE_SLUG if smoke else FULL_SLUG
    kernel_ref = f"{user}/{slug}"
    out_dir = HERE / ("kaggle_smoke_output" if smoke else "kaggle_output")
    out_dir.mkdir(parents=True, exist_ok=True)
    files, _ = api.kernels_output(kernel_ref, path=str(out_dir), force=True, quiet=False)
    print("Downloaded:", files)
    zpath = out_dir / "results_llama31_h5.zip"
    if zpath.exists():
        run_dst = HERE / "run_llama31_h5"
        run_dst.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(run_dst)
        print(f"Extracted results to {run_dst}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("push", "status", "logs", "pull"):
        sp = sub.add_parser(name)
        sp.add_argument("--smoke", action="store_true")
        if name == "push":
            sp.add_argument("--meta-model-source", action="store_true", help="Attach the gated Meta Kaggle Model (unused since the Tulu amendment)")
            sp.add_argument("--no-run", action="store_true")
            sp.add_argument("--acc", default=ACCELERATOR_DEFAULT, help="Kaggle accelerator, e.g. TpuV5E8 or NvidiaTeslaT4")
    args = p.parse_args()
    if args.cmd == "push":
        cmd_push(smoke=args.smoke, acc=args.acc, no_model_source=not args.meta_model_source, no_run=args.no_run)
    elif args.cmd == "status":
        cmd_status(smoke=args.smoke)
    elif args.cmd == "logs":
        cmd_logs(smoke=args.smoke)
    elif args.cmd == "pull":
        cmd_pull(smoke=args.smoke)


if __name__ == "__main__":
    main()
