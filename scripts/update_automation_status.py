#!/usr/bin/env python3
"""Write a safe, aggregate-only public snapshot after a successful catalog validation."""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def read_json(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))

def main():
    catalog = read_json(ROOT / "catalog.json", {})
    scan = read_json(ROOT / "data/fanza_candidates.json", {})
    queue = read_json(ROOT / "data/fanza_priority_review.json", {})
    publish = read_json(ROOT / "data/fanza_publish_summary.json", {})
    works = catalog.get("works", [])
    performers = catalog.get("performers", [])
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    status = {
        "schemaVersion": 1,
        "status": "success",
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "run": {
            "id": run_id,
            "number": os.environ.get("GITHUB_RUN_NUMBER", ""),
            "startedAt": os.environ.get("GITHUB_RUN_STARTED_AT", ""),
            "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "url": f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else "",
        },
        "catalog": {
            "version": catalog.get("version", ""),
            "updatedAt": catalog.get("updatedAt", ""),
            "works": len(works),
            "performers": len(performers),
        },
        "scan": {
            "apiTotalCount": scan.get("apiTotalCount"),
            "fetched": scan.get("fetched", 0),
            "actressDiscoveryFetched": scan.get("actressDiscoveryFetched", 0),
            "actressDiscoveryProfiles": scan.get("actressDiscoveryProfiles", 0),
            "makerDiscoveryFetched": scan.get("makerDiscoveryFetched", 0),
            "makerDiscoveryProfiles": scan.get("makerDiscoveryProfiles", 0),
            "makerDiscoveryAttempted": scan.get("makerDiscoveryAttempted", 0),
            "makerDiscoveryErrors": scan.get("makerDiscoveryErrors", 0),
            "seriesDiscoveryFetched": scan.get("seriesDiscoveryFetched", 0),
            "seriesDiscoveryProfiles": scan.get("seriesDiscoveryProfiles", 0),
            "seriesDiscoveryAttempted": scan.get("seriesDiscoveryAttempted", 0),
            "seriesDiscoveryErrors": scan.get("seriesDiscoveryErrors", 0),
            "genreDiscoveryFetched": scan.get("genreDiscoveryFetched", 0),
            "genreDiscoveryProfiles": scan.get("genreDiscoveryProfiles", 0),
            "genreDiscoveryAttempted": scan.get("genreDiscoveryAttempted", 0),
            "genreDiscoveryErrors": scan.get("genreDiscoveryErrors", 0),
            "combinedRowsReviewed": scan.get("combinedRowsReviewed", scan.get("fetched", 0)),
            "newCandidates": scan.get("newCandidates", 0),
            "vrCandidates": scan.get("vrCandidates", 0),
            "skippedExistingOrIncomplete": scan.get("skippedExistingOrIncomplete", 0),
        },
        "review": {
            "priorityBatch": queue.get("priorityBatch", {}),
            "candidatePoolAfterConservativeScreen": queue.get("candidatePoolAfterConservativeScreen", 0),
        },
        "publication": {
            "eligibleAfterStrictChecks": publish.get("eligibleAfterStrictChecks", 0),
            "publicationCapApplied": publish.get("publicationCapApplied", 20),
            "publishedThisRun": publish.get("publishedThisRun", 0),
            "newPerformersThisRun": publish.get("newPerformersThisRun", 0),
        },
        "note": "この表示は正常終了した最新の自動処理記録です。候補数は公開数ではなく、公開は厳格な条件を通過した作品に限られます。"
    }
    output = ROOT / "automation-status.json"
    output.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Automation status saved: {len(works)} works, {len(performers)} performers; published this run: {status['publication']['publishedThisRun']}.")

if __name__ == "__main__":
    main()
