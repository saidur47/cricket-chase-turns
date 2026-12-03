import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(
        description="Download Cricsheet's all-matches JSON archive to a new file or inspect an existing copy."
    )
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw/all_json.zip")
    target = parser.parse_args().output.resolve()
    source = json.loads((ROOT / "results/source.json").read_text(encoding="utf8"))
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            draft = Path(tmp.name)
        try:
            with (
                urlopen(source["url"], timeout=120) as response,
                draft.open("wb") as out,
            ):
                shutil.copyfileobj(response, out)
            with ZipFile(draft) as archive:
                if "README.txt" not in archive.namelist():
                    raise ValueError("The response is not a Cricsheet archive.")
            os.replace(draft, target)
        finally:
            draft.unlink(missing_ok=True)
    with target.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    print(target, checksum, sep="\n")
    print(
        "Matches the reference snapshot."
        if checksum == source["sha256"]
        else "Different snapshot. A new build may produce different cohorts and metrics."
    )


if __name__ == "__main__":
    main()
