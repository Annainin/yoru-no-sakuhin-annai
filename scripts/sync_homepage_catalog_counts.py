#!/usr/bin/env python3
"""Refresh homepage catalog totals after an automation commit is rebased."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sync(root=ROOT):
    """Synchronize the catalog description and homepage counters with catalog data."""
    catalog_path = root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    works = len(catalog.get("works", []))
    performers = len(catalog.get("performers", []))
    catalog["description"] = (
        f"FANZA/DMM公式APIの商品情報を基準に自動掲載。掲載作品{works}件、出演者{performers}名。"
        "重複・必須情報・商品コード・画像・リンクの整合性を確認して更新。"
    )
    catalog_path.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    path = root / "index.html"
    html = path.read_text(encoding="utf-8")
    html = re.sub(r'(<strong id="statWorks">)\d+(</strong>)', rf'\g<1>{works}\2', html)
    html = re.sub(r'(<strong id="statActors">)\d+(</strong>)', rf'\g<1>{performers}\2', html)
    html = re.sub(r"掲載作品\d+件", f"掲載作品{works}件", html)
    path.write_text(html, encoding="utf-8")
    print(f"Catalog description and homepage totals synchronized: {works} works, {performers} performers.")
    return works, performers


def main():
    sync()


if __name__ == "__main__":
    main()
