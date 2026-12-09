"""Copy the latest register download from the Databricks volume into data/raw (byte for byte).

    python jobs/pull_snapshot.py --profile donegal
    python jobs/ingest_ppr.py --target local --profile donegal --saved data/raw/ppr/<date>
    python jobs/run_pipeline.py --profile donegal --start clean

The Databricks refresh downloads the register itself and archives the untouched zip in the
profile's volume. Reusing those exact bytes locally guarantees both sides build the same
snapshot (and so the same release ID), and avoids re-downloading from the PSRA site.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

ACQUISITIONS = "acquisitions/psra_ppr"


def main() -> int:
    from databricks.sdk import WorkspaceClient

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="donegal")
    parser.add_argument("--cli-profile", default="ireland-rsi")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((root / "config" / "profiles" / f"{args.profile}.yml").read_text(
        encoding="utf-8"))
    volume = cfg["storage"]["databricks"]["objects"].rstrip("/")
    w = WorkspaceClient(profile=args.cli_profile)

    records = sorted(e.path for e in w.files.list_directory_contents(f"{volume}/{ACQUISITIONS}")
                     if e.path.endswith(".json"))
    if not records:
        print("no acquisitions in the volume yet")
        return 1
    record = json.loads(w.files.download(records[-1]).contents.read())
    digest = record["archive"]["sha256"]
    raw = root / "data" / "raw" / "ppr"
    for saved in sorted(raw.glob("*/manifest.json")):
        if json.loads(saved.read_text(encoding="utf-8"))["archive"]["sha256"] == digest:
            print(f"already saved: {saved.parent.relative_to(root)} ({digest[:12]})")
            return 0
    out = raw / record["retrieved_utc"][:10]
    body = w.files.download(f"{volume}/objects/sha256/{digest[:2]}/{digest}.zip").contents.read()
    if hashlib.sha256(body).hexdigest() != digest or len(body) != record["archive"]["bytes"]:
        raise RuntimeError("downloaded archive does not match its acquisition record")

    out.mkdir(parents=True, exist_ok=True)
    (out / "PPR-ALL.zip").write_bytes(body)
    manifest = {
        "acquisition_id": record["acquisition_id"],
        "source_url": record["url"],
        "discovered_via": f"Copied byte for byte from {volume} (the Databricks job's download)",
        "retrieved_utc": record["retrieved_utc"],
        "source_last_modified_http": record["headers"].get("last-modified"),
        "archive": {"path": "PPR-ALL.zip", "bytes": len(body), "sha256": digest},
        "members": record["members"],
        "status": "landed",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    headers = [f"HTTP/1.1 {record['http_status']} OK"] + [
        f"{k}: {v}" for k, v in record["headers"].items() if k != "set-cookie"]
    (out / "headers.txt").write_text("\n".join(headers) + "\n", encoding="latin-1")
    (out / "retrieved_utc.txt").write_text(record["retrieved_utc"] + "\n", encoding="utf-8")
    print(f"saved {out.relative_to(root)}: {len(body):,} bytes, sha256 {digest[:12]}, "
          f"source last modified {manifest['source_last_modified_http']}")
    return 0


if __name__ == "__main__":
    if exit_code := main():
        sys.exit(exit_code)
