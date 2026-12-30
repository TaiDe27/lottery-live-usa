"""Weekly: publish the data pages' CSVs (from a site build's /downloads/) as new versions of our Kaggle and Hugging Face
datasets. A dataset whose CSVs are byte-identical to what Hugging Face already holds is skipped on both platforms, so
no empty versions are made. Only the CSV files are replaced: each platform's own description/card is left as is.

Usage (GitHub Actions, .github/workflows/publish-datasets.yml):
  KAGGLE_API_TOKEN=… HF_TOKEN=… python3 tools/publish_datasets.py --site _site [--dry-run]"""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

DATASETS = [
    {"files": ["pick-3-draws.csv", "pick-3-randomness-by-game.csv"],
     "kaggle": "lotteryliveusa/us-pick-3-lottery-drawings-1980-present", "hf": "lotteryliveusa/us-pick-3-draws"},
    {"files": ["powerball-number-frequency-draws.csv", "powerball-number-frequency.csv",
               "mega-millions-number-frequency-draws.csv", "mega-millions-number-frequency.csv"],
     "kaggle": "lotteryliveusa/powerball-and-mega-millions-winning-numbers", "hf": "lotteryliveusa/powerball-mega-millions-draws"},
]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hf_current(repo: str, name: str) -> bytes | None:
    try:
        with urllib.request.urlopen(f"https://huggingface.co/datasets/{repo}/resolve/main/{name}", timeout=60) as r:
            return r.read()
    except Exception:  # noqa: BLE001  (missing file, or HF unreachable: treat as changed)
        return None


def latest_date(path: Path) -> str:
    with path.open() as f:
        return max((row["draw_date"] for row in csv.DictReader(f)), default="")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="_site")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    downloads = Path(args.site) / "downloads"
    failures = 0
    for ds in DATASETS:
        paths = [downloads / n for n in ds["files"]]
        missing = [p.name for p in paths if not p.exists()]
        if missing:
            print(f"::error::{ds['hf']}: missing from the build: {missing}")
            failures += 1
            continue
        changed = [p.name for p in paths if sha(p.read_bytes()) != sha(hf_current(ds["hf"], p.name) or b"")]
        if not changed:
            print(f"{ds['hf']}: no change, skipped")
            continue
        draws_file = next(p for p in paths if p.name.endswith("draws.csv"))
        message = f"Drawings up to {latest_date(draws_file)}"
        print(f"{ds['hf']}: {len(changed)} changed file(s) {changed} -> {message}")
        if args.dry_run:
            continue

        # Hugging Face: one commit replacing the CSVs (README / dataset card untouched).
        try:
            from huggingface_hub import CommitOperationAdd, HfApi
            HfApi(token=os.environ["HF_TOKEN"]).create_commit(
                repo_id=ds["hf"], repo_type="dataset", commit_message=message,
                operations=[CommitOperationAdd(path_in_repo=p.name, path_or_fileobj=str(p)) for p in paths])
            print(f"  Hugging Face: committed")
        except Exception as e:  # noqa: BLE001
            print(f"::error::Hugging Face {ds['hf']}: {e}")
            failures += 1

        # Kaggle: a new dataset version from a folder holding the CSVs and the dataset id.
        with tempfile.TemporaryDirectory() as tmp:
            for p in paths:
                (Path(tmp) / p.name).write_bytes(p.read_bytes())
            (Path(tmp) / "dataset-metadata.json").write_text(json.dumps({"id": ds["kaggle"]}))
            r = subprocess.run(["kaggle", "datasets", "version", "-p", tmp, "-m", message], capture_output=True, text=True)
            print("  Kaggle:", (r.stdout + r.stderr).strip().splitlines()[-1:] or "")
            if r.returncode != 0 or "error" in (r.stdout + r.stderr).lower():
                print(f"::error::Kaggle {ds['kaggle']}: {(r.stdout + r.stderr).strip()[:500]}")
                failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
