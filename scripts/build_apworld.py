"""Package archipelago_status as archipelago_status.apworld."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "archipelago_status"
OUTPUT = ROOT / "dist" / "archipelago_status.apworld"


def main() -> None:
    manifest = json.loads((SOURCE / "archipelago.json").read_text(encoding="utf-8"))
    manifest["version"] = 7
    manifest["compatible_version"] = 7
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SOURCE.rglob("*")):
            if path.is_dir() or path.name == "__pycache__" or path.suffix == ".pyc":
                continue
            relative = Path("archipelago_status") / path.relative_to(SOURCE)
            if path.name == "archipelago.json":
                archive.writestr(str(relative).replace("\\", "/"), json.dumps(manifest, indent=2) + "\n")
            else:
                archive.write(path, str(relative).replace("\\", "/"))
    print(OUTPUT)


if __name__ == "__main__":
    main()
