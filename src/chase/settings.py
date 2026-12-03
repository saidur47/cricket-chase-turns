from dataclasses import dataclass
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
SEED = 5930
CUTOFF = "2026-11-03"
TRAIN_END = "2022-01-01"
TEST_START = "2023-01-01"
ARCHIVE_URL = "https://cricsheet.org/downloads/all_json.zip"
PHASES = ("Powerplay", "Middle", "Death")
EVENTS = ("Start", "Dot", "Runs", "Four", "Six", "Wicket", "Extras", "Other")


@dataclass(frozen=True)
class Format:
    key: str
    overs: int
    first: int
    second: int
    window: int
    types: tuple

    @property
    def balls(self):
        return self.overs * 6

    def phase(self, legal_before):
        return int(legal_before >= self.first * 6) + int(
            legal_before >= self.second * 6
        )


FORMATS = {
    "t20": Format("t20", 20, 6, 15, 12, ("T20", "IT20")),
    "oneday": Format("oneday", 50, 10, 40, 30, ("ODI", "ODM")),
}


def split(date):
    return (
        "train" if date < TRAIN_END else "validation" if date < TEST_START else "test"
    )


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf8",
    )


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))
