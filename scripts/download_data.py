"""Download the UCI Online Retail II dataset into data/raw/ (not committed).

Online Retail II, D. Chen, UCI Machine Learning Repository, CC BY 4.0,
https://doi.org/10.24432/C5CG6D

The UCI server sometimes resets long downloads, so the script retries and
checks that the zip is complete before extracting it.

    python scripts/download_data.py
"""

from __future__ import annotations

import time
import urllib.request
import zipfile
from pathlib import Path

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
XLSX = RAW / "online_retail_II.xlsx"


def download(attempts: int = 5) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    if XLSX.exists():
        print(f"Already downloaded: {XLSX}")
        return XLSX
    target = RAW / "online_retail_ii.zip"
    for i in range(1, attempts + 1):
        try:
            print(f"Downloading {URL} (attempt {i}) ...")
            urllib.request.urlretrieve(URL, target)
            with zipfile.ZipFile(target) as z:
                if z.testzip() is None:
                    z.extractall(RAW)
                    print(f"Saved {XLSX}")
                    return XLSX
        except (OSError, zipfile.BadZipFile) as e:
            print(f"  failed: {e}")
            time.sleep(3 * i)
    raise SystemExit("Download failed. Download the zip by hand from "
                     "https://archive.ics.uci.edu/dataset/502/online+retail+ii and unzip it into data/raw/.")


if __name__ == "__main__":
    download()
