"""Download the public source documents into data/raw/ and record their SHA-256."""

import hashlib
import json
from pathlib import Path

import requests

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

# The AI Act comes from the Publications Office Cellar API (same XHTML as EUR-Lex),
# because eur-lex.europa.eu sits behind a WAF challenge that blocks scripts.
SOURCES = {
    "ai_act.html": "https://publications.europa.eu/resource/celex/32024R1689",
    "easa_cp_issue2.pdf": "https://www.easa.europa.eu/en/downloads/139504/en",
    "easa_cp_issue3_proposed.pdf": (
        "https://www.easa.europa.eu/sites/default/files/dfu/"
        "easa_concept_paper_guidance_for_artificial_intelligence_applications_proposed_issue_03.pdf"
    ),
}


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, url in SOURCES.items():
        headers = {
            "User-Agent": "compliance-assistant/0.1",
            "Accept": "application/xhtml+xml, application/pdf",
            "Accept-Language": "eng",
        }
        resp = requests.get(url, headers=headers, timeout=120)
        resp.raise_for_status()
        if len(resp.content) < 100_000:
            raise RuntimeError(f"{name}: suspiciously small response ({len(resp.content)} bytes)")
        (RAW / name).write_bytes(resp.content)
        manifest[name] = {"url": url, "sha256": hashlib.sha256(resp.content).hexdigest()}
        print(f"{name}: {len(resp.content):,} bytes")
    (RAW / "manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
