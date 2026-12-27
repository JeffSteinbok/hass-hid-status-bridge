"""Read the sole version source or propose a strictly increasing semver."""

import argparse
import json
import re
from pathlib import Path

MANIFEST = Path("custom_components/hid_status_bridge/manifest.json")
PARTS = ("major", "minor", "patch")


def version(path: Path, bump: str | None = None) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    current = data["version"]
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", current):
        raise ValueError("Expected a stable semantic version")
    if not bump:
        return current
    i = PARTS.index(bump)
    parts = list(map(int, current.split(".")))
    parts[i] += 1
    parts[i + 1 :] = [0] * (2 - i)
    data["version"] = ".".join(map(str, parts))
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data["version"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bump", choices=PARTS)
    print(version(MANIFEST, parser.parse_args().bump))
