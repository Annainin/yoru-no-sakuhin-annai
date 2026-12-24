#!/usr/bin/env python3
"""Refresh homepage catalog totals after an automation commit is rebased."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
works = len(catalog.get("works", []))
performers = len(catalog.get("performers", []))
path = ROOT / "index.html"
html = path.read_text(encoding="utf-8")
html = re.sub(r'(<strong id="statWorks">)\d+(</strong>)', rf'\g<1>{works}\2', html)
html = re.sub(r'(<strong id="statActors">)\d+(</strong>)', rf'\g<1>{performers}\2', html)
html = re.sub(r"掲載作品\d+件", f"掲載作品{works}件", html)
path.write_text(html, encoding="utf-8")
print(f"Homepage catalog totals synchronized: {works} works, {performers} performers.")
