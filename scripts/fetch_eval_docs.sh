#!/usr/bin/env bash
# Downloads the two public benchmark PDFs into data/evaluation/documents/.
# The PDFs are not committed; their sources and licences are in data/evaluation/SOURCES.md.
# Checksums are pinned so every run of the benchmark uses byte-identical files.
set -euo pipefail

cd "$(dirname "$0")/.."
DEST="data/evaluation/documents"
mkdir -p "$DEST"

fetch() {
  local name="$1" url="$2" sha="$3"
  if [[ ! -f "$DEST/$name" ]]; then
    echo "Downloading $name"
    curl -fL --retry 2 -o "$DEST/$name.part" "$url"
    mv "$DEST/$name.part" "$DEST/$name"
  fi
  local actual
  actual="$(shasum -a 256 "$DEST/$name" | cut -d' ' -f1)"
  if [[ -z "$sha" ]]; then
    echo "  $name sha256 (not pinned yet): $actual"
  elif [[ "$actual" != "$sha" ]]; then
    echo "  $name: checksum mismatch (expected $sha, got $actual)" >&2
    exit 1
  else
    echo "  $name: OK"
  fi
}

# NIST AI 100-1, AI Risk Management Framework 1.0 (January 2023). U.S. government work.
fetch "nist-ai-rmf-1.0.pdf" "https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf" \
  "7576edb531d9848825814ee88e28b1795d3a84b435b4b797d3670eafdc4a89f1"
# Es, James, Espinosa-Anke, Schockaert, "Ragas: Automated Evaluation of Retrieval
# Augmented Generation", arXiv:2309.15217v2. CC BY 4.0.
fetch "ragas-2309.15217v2.pdf" "https://arxiv.org/pdf/2309.15217v2" \
  "6c24762a3f277fd120ed1adf34b01420ecf92f18ff6d1b5435fa0a09cb804ecb"
