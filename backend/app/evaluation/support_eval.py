"""Claim-level support check: labelled pairs and scorer comparison (Milestone 10, step 2).

    python -m app.evaluation.support_eval build --runs support-a support-b
    python -m app.evaluation.support_eval score [--scorers overlap nli-base ...]

`build` reads answer runs that recorded their prompt sources and writes
data/evaluation/support_pairs.json: every cited claim of every answer (kind "real",
drafted as supported) plus one deliberately unsupported pair per claim, rotating kinds:
- "swap": the same claim cited to another passage the model was given for that question;
- "altered": the claim with one number or name changed;
- "other_item": a claim from another question, cited to this claim's passages.
The file holds references (item, source ids) and claim text, never passage text: passages
are read from the (git-ignored) run results when scoring. Labels start as drafts; a
reviewed pair has status "reviewed".

`score` compares scorers: ROC AUC, unsupported pairs caught at the threshold where at most
2% (and 5%) of supported pairs are flagged, time per claim, memory.
"""

import argparse
import json
import random
import re
import time
from pathlib import Path
from typing import Any

from app.evaluation.memory import memory_snapshot
from app.generation.support import (
    MeanScorer,
    NLIScorer,
    OverlapScorer,
    RelevanceScorer,
    SupportScorer,
    extract_claims,
)

DATA = Path(__file__).resolve().parents[3] / "data" / "evaluation"
RESULTS = DATA / "results"
PAIRS = DATA / "support_pairs.json"
SEED = 42
KINDS = ("swap", "altered", "other_item")

_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.]*\d)")
_NAME = re.compile(r"(?<=\s)([A-Z][a-z]{2,})\b")


def load_runs(labels: list[str]) -> dict[str, dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    for label in labels:
        files = sorted(RESULTS.glob(f"*-{label}.json"))
        if not files:
            raise SystemExit(f"No results for run {label!r} in {RESULTS}")
        for item in json.loads(files[-1].read_text(encoding="utf-8"))["items"]:
            items[item["id"]] = item
    return items


def _alter_number(claim: str) -> str | None:
    match = _NUMBER.search(claim)
    if not match:
        return None
    raw = match.group(1)
    value = float(raw)
    if raw.isdigit() and 1900 <= value <= 2100:
        new = str(int(value) + 3)  # a year
    elif "." in raw:
        decimals = len(raw.split(".")[1])
        new = f"{value * 1.25 + 0.1:.{decimals}f}"
    else:
        new = str(int(value) + 1 if value <= 12 else round(value * 1.25))
    return claim[: match.start(1)] + new + claim[match.end(1) :]


def _alter_name(claim: str, candidates: list[str], rng: random.Random) -> str | None:
    names = [m for m in _NAME.finditer(claim)]
    pool = [c for c in candidates if c not in claim]
    if not names or not pool:
        return None
    target = rng.choice(names)
    return claim[: target.start(1)] + rng.choice(pool) + claim[target.end(1) :]


def build(labels: list[str]) -> list[dict[str, Any]]:
    rng = random.Random(SEED)  # noqa: S311 — reproducible sampling, not security
    items = load_runs(labels)
    real: list[dict[str, Any]] = []
    for item in items.values():
        if not item.get("answer") or item.get("outcome") == "abstain" or not item.get("sources"):
            continue
        for n, claim in enumerate(extract_claims(item["answer"]), start=1):
            real.append(
                {
                    "id": f"{item['id']}-c{n}",
                    "item": item["id"],
                    "claim": claim.text,
                    "sources": list(claim.source_ids),
                    "kind": "real",
                    "label": "supported",
                    "status": "draft",
                    "note": "",
                }
            )
    pairs = list(real)
    for i, pair in enumerate(real):
        item = items[pair["item"]]
        uncited = [s for s in item["sources"] if s["id"] not in pair["sources"]]
        kinds = KINDS[i % 3 :] + KINDS[: i % 3]  # rotate; fall back to the next kind
        for kind in kinds:
            negative = dict(pair, id=f"{pair['id']}-{kind}", kind=kind, label="unsupported")
            if kind == "swap":
                if not uncited:
                    continue
                negative["sources"] = [rng.choice(uncited)["id"]]
            elif kind == "altered":
                text = _alter_number(pair["claim"])
                if text is None:
                    names = sorted({m for s in uncited for m in _NAME.findall(" " + s["text"])})
                    text = _alter_name(pair["claim"], names, rng)
                if text is None or text == pair["claim"]:
                    continue
                negative["claim"] = text
            else:
                docs = {s["document"] for s in item["sources"]}
                others = [
                    p
                    for p in real
                    if p["item"] != pair["item"]
                    and not ({s["document"] for s in items[p["item"]]["sources"]} & docs)
                ]
                if not others:
                    continue
                negative["claim"] = rng.choice(others)["claim"]
            pairs.append(negative)
            break
    return pairs


def passages_for(pair: dict[str, Any], items: dict[str, dict[str, Any]]) -> list[str]:
    by_id = {s["id"]: s["text"] for s in items[pair["item"]]["sources"]}
    return [by_id[s] for s in pair["sources"] if s in by_id]


def _auc(supported: list[float], unsupported: list[float]) -> float:
    """Probability that a supported pair scores above an unsupported one (ties: half)."""
    wins = sum(1.0 if s > u else 0.5 if s == u else 0.0 for s in supported for u in unsupported)
    return wins / (len(supported) * len(unsupported))


def _caught_at(supported: list[float], unsupported: list[float], alarm: float) -> tuple:
    """Highest threshold flagging at most `alarm` of supported pairs; share caught."""
    ordered = sorted(supported)
    allowed = int(alarm * len(ordered))
    threshold = ordered[allowed] if allowed < len(ordered) else ordered[-1] + 1e-9
    caught = sum(1 for u in unsupported if u < threshold) / len(unsupported)
    return threshold, caught


def make_scorers(names: list[str]) -> list[SupportScorer]:
    scorers: list[SupportScorer] = []
    for name in names:
        if name.startswith("mean:"):
            parts = make_scorers(name.removeprefix("mean:").split("+"))
            scorers.append(MeanScorer(*parts))
        elif name == "overlap":
            scorers.append(OverlapScorer())
        elif name.startswith("nli-"):
            size, _, variant = name.removeprefix("nli-").partition(":")
            premise, _, combine = (variant or "passage:each").partition(":")
            scorers.append(
                NLIScorer(
                    f"cross-encoder/nli-deberta-v3-{size}",
                    premise=premise or "passage",  # type: ignore[arg-type]
                    combine=combine or "each",  # type: ignore[arg-type]
                )
            )
        elif name == "relevance-bge":
            from app.retrieval.reranker import CrossEncoderReranker  # noqa: PLC0415

            scorers.append(RelevanceScorer(CrossEncoderReranker("BAAI/bge-reranker-base")))
        else:
            raise SystemExit(f"Unknown scorer {name!r}")
    return scorers


def score(names: list[str], reviewed_only: bool) -> dict[str, Any]:
    data = json.loads(PAIRS.read_text(encoding="utf-8"))
    items = load_runs(data["runs"])
    pairs = [p for p in data["pairs"] if p["label"] in ("supported", "unsupported")]
    if reviewed_only:
        pairs = [p for p in pairs if p["status"] == "reviewed"]
    report: dict[str, Any] = {"pairs": len(pairs), "scorers": {}}
    for scorer in make_scorers(names):
        if hasattr(scorer, "warm_up"):
            scorer.warm_up()
        started = time.perf_counter()
        scores = {p["id"]: scorer.score(p["claim"], passages_for(p, items)) for p in pairs}
        elapsed = time.perf_counter() - started
        sup = [scores[p["id"]] for p in pairs if p["label"] == "supported"]
        uns = [scores[p["id"]] for p in pairs if p["label"] == "unsupported"]
        by_kind = {}
        for kind in KINDS:
            kind_scores = [scores[p["id"]] for p in pairs if p["kind"] == kind]
            if kind_scores:
                by_kind[kind] = round(_auc(sup, kind_scores), 3)
        t2, c2 = _caught_at(sup, uns, 0.02)
        t5, c5 = _caught_at(sup, uns, 0.05)
        report["scorers"][scorer.name] = {
            "auc": round(_auc(sup, uns), 3),
            "auc_by_kind": by_kind,
            "caught_at_2pct_alarms": round(c2, 3),
            "threshold_2pct": round(t2, 4),
            "caught_at_5pct_alarms": round(c5, 3),
            "threshold_5pct": round(t5, 4),
            "ms_per_claim": round(1000 * elapsed / len(pairs), 1),
            "memory": memory_snapshot(),
            "scores": scores,  # unrounded: rounding turns tiny NLI scores into ties
        }
        print(
            f"{scorer.name:45s} AUC {report['scorers'][scorer.name]['auc']:.3f} "
            f"caught@2% {c2:.0%} caught@5% {c5:.0%} "
            f"{1000 * elapsed / len(pairs):.0f} ms/claim {by_kind}"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--runs", nargs="+", required=True)
    s = sub.add_parser("score")
    s.add_argument(
        "--scorers",
        nargs="+",
        default=["overlap", "nli-small", "nli-base", "relevance-bge"],
        help="overlap, nli-small|nli-base[:passage|sentence|window[:each|joined]], "
        "relevance-bge, or mean:<scorer>+<scorer>",
    )
    s.add_argument("--reviewed-only", action="store_true")
    s.add_argument("--out", type=Path, help="write the full report (with scores) as JSON")
    args = parser.parse_args()
    if args.command == "build":
        if PAIRS.exists():
            raise SystemExit(f"{PAIRS} exists; labels may have been reviewed. Move it first.")
        pairs = build(args.runs)
        PAIRS.write_text(
            json.dumps({"runs": args.runs, "seed": SEED, "pairs": pairs}, indent=2) + "\n",
            encoding="utf-8",
        )
        counts = {k: sum(1 for p in pairs if p["kind"] == k) for k in ("real", *KINDS)}
        print(f"Wrote {len(pairs)} pairs to {PAIRS}: {counts}")
    else:
        report = score(args.scorers, args.reviewed_only)
        if args.out:
            args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
