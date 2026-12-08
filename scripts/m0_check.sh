#!/bin/bash
# Enoch — Milestone 0 environment check.
# Run from anywhere:  bash ~/Documents/"school course"/proj/enoch/scripts/m0_check.sh
# Writes everything to storage/m0_report.txt (git-ignored) so Claude can read it.
set -u
cd "$(dirname "$0")/.." || exit 1
mkdir -p storage
OUT=storage/m0_report.txt
exec > >(tee "$OUT") 2>&1
echo "Enoch M0 report — $(date)"

echo; echo "== System"
sw_vers -productVersion
echo "RAM bytes: $(sysctl -n hw.memsize)"

echo; echo "== Step A: Python 3.14 + sentence-transformers"
mkdir -p backend
[ -d backend/.venv ] || /opt/homebrew/bin/python3.14 -m venv backend/.venv
backend/.venv/bin/python --version
if backend/.venv/bin/pip install -q -U pip sentence-transformers; then
backend/.venv/bin/python - <<'PY'
import time, torch, sentence_transformers as st
from sentence_transformers import SentenceTransformer
m = SentenceTransformer("BAAI/bge-small-en-v1.5")
e = m.encode(["Enoch test sentence."], normalize_embeddings=True)
print("torch", torch.__version__, "| sentence-transformers", st.__version__)
print("mps available:", torch.backends.mps.is_available(), "| device used:", m.device)
print("max_seq_length:", m.max_seq_length, "| embedding shape:", e.shape)
docs = ["This is sentence number %d about retrieval and documents." % i for i in range(256)]
t = time.time(); m.encode(docs, batch_size=32, normalize_embeddings=True)
print("256 short sentences embedded in %.2f s" % (time.time() - t))
PY
else
  echo "STEP A FAILED: pip install did not succeed (see errors above)"
fi

echo; echo "== Step B: Ollama candidates"
ollama --version
for m in llama3.2:3b qwen3:4b; do
  echo; echo "---- $m"
  ollama pull "$m"
  ollama run "$m" --verbose "In two sentences, what is retrieval-augmented generation?"
  ollama ps
  ollama stop "$m" 2>/dev/null
done

echo; echo "== Done. Report saved to $OUT"
