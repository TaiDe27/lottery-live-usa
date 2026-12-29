"""Builds upload-ready folders for Kaggle / Hugging Face from a site build: the CSVs from _site/downloads plus each
dataset's README and Kaggle metadata.

Usage: python3 datasets/package.py --site _site --out /path/to/folder [--kaggle-user NAME]
Then, per dataset folder: `kaggle datasets create -p <folder>` (first time) or
`kaggle datasets version -p <folder> -m "New drawings"` (updates)."""
import argparse
import json
import shutil
from pathlib import Path

HERE = Path(__file__).parent
DATASETS = {
    "us-pick-3-draws": {
        "title": "US Pick 3 Lottery Drawings (1980-present)",
        "subtitle": "56,000+ Pick 3 / Cash 3 / Daily 3 drawings from 79 US games, with randomness tests",
        "keywords": ["games", "gambling", "united states", "statistical analysis", "time series analysis"],
        "files": ["pick-3-draws.csv", "pick-3-randomness-by-game.csv"],
    },
    "powerball-mega-millions-draws": {
        "title": "Powerball and Mega Millions Winning Numbers",
        "subtitle": "Every drawing under the current rules, with number frequency tables",
        "keywords": ["games", "gambling", "united states", "statistical analysis"],
        "files": ["powerball-number-frequency-draws.csv", "powerball-number-frequency.csv",
                  "mega-millions-number-frequency-draws.csv", "mega-millions-number-frequency.csv"],
    },
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="_site")
    ap.add_argument("--out", required=True)
    ap.add_argument("--kaggle-user", default="KAGGLE_USERNAME")
    args = ap.parse_args()
    for slug, meta in DATASETS.items():
        folder = Path(args.out) / slug
        folder.mkdir(parents=True, exist_ok=True)
        readme = (HERE / slug / "README.md").read_text()
        for name in meta["files"]:
            shutil.copy(Path(args.site) / "downloads" / name, folder / name)
        shutil.copy(HERE / slug / "README.md", folder / "README.md")
        (folder / "dataset-metadata.json").write_text(json.dumps({
            "title": meta["title"], "subtitle": meta["subtitle"], "id": f"{args.kaggle_user}/{slug}",
            "licenses": [{"name": "CC-BY-4.0"}], "keywords": meta["keywords"], "description": readme,
            "resources": [{"path": name} for name in meta["files"]],
        }, indent=2) + "\n")
        print(folder, sorted(p.name for p in folder.iterdir()))


if __name__ == "__main__":
    main()
