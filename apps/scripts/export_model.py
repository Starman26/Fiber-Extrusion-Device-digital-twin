"""Exports the model catalog to apps/gui/src/data/model.json so the GUI shows what the code runs."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from twin.catalog import build_catalog


def main():
    path = os.path.join(ROOT, "apps", "gui", "src", "data", "model.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    catalog = build_catalog()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(catalog, fh, indent=2, ensure_ascii=False)
    count = sum(len(c["equations"]) for c in catalog["components"])
    print(f"{len(catalog['components'])} components, {count} equations -> {os.path.relpath(path, ROOT)}")


if __name__ == "__main__":
    main()
