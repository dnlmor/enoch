# Benchmark documents

The PDFs are not stored in the repository. Download the public ones with
`scripts/fetch_eval_docs.sh` (checksums are pinned) and generate the synthetic ones with
`cd backend && python -m app.evaluation.synthetic ../data/evaluation/documents`.
`make eval` does both.

| Key | File | Source | Licence |
|---|---|---|---|
| `nist` | `nist-ai-rmf-1.0.pdf` | NIST AI 100-1, *Artificial Intelligence Risk Management Framework (AI RMF 1.0)*, January 2023. https://doi.org/10.6028/NIST.AI.100-1 | Work of the U.S. Government, not subject to copyright protection in the United States (17 U.S.C. §105). May be protected in other countries. |
| `ragas` | `ragas-2309.15217v2.pdf` | Shahul Es, Jithin James, Luis Espinosa-Anke, Steven Schockaert, *Ragas: Automated Evaluation of Retrieval Augmented Generation*, arXiv:2309.15217v2. https://arxiv.org/abs/2309.15217v2 | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ |
| `northwind` | `northwind-annual-report-2025.pdf` | Synthetic, `backend/app/evaluation/synthetic.py` | Project's own work. Company, people and figures are fictional. |
| `lecture` | `mkt512-lecture4-consumer-behaviour.pdf` | Synthetic, `backend/app/evaluation/synthetic.py` | Project's own work. Course, lecturer and dates are fictional. |

The questions and answer key in `benchmark.json` are the project's own work. Short
phrases from the public documents appear in it as expected facts.
