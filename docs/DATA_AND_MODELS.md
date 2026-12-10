# Data and model provenance

| Asset | Source and status |
|---|---|
| Official forms, policies, SVG diagrams, estimate and expected results | Organizer repository, imported from commit `0209b9e4236378977a51bbbd55dc120bc129a570`; synthetic demonstration data. Retain the organizer's notices and usage context. |
| Root `auto-policy-synthetic.md` | Organizer synthetic contract; clauses C-01 through C-05. |
| `claimlens_best.pt` | User-supplied checkpoint, attributed by the team to [banasmitajena/claimlens2 notebook outputs](https://www.kaggle.com/code/banasmitajena/claimlens2/output). Training dataset, exact notebook version and checkpoint redistribution terms have not yet been independently verified. |
| `agent/Image agent/LICENSE` | User-provided Apache 2.0 notice naming Paul Ganssle and Stan Ulbrych. The text does not identify the checkpoint or training dataset; it is not sufficient evidence of those assets' license. |
| Ultralytics runtime | [Ultralytics license](https://www.ultralytics.com/license): AGPL-3.0 or commercial licensing, subject to the applicable terms. The adjacent Apache notice does not override this dependency's terms. |
| `intfloat/multilingual-e5-small` | [Hugging Face model card](https://huggingface.co/intfloat/multilingual-e5-small), MIT. Download command saves the model revision in `rag_model.json`. |
| Tesseract language files | English/French assets in `agent/PDF agent/models/tessdata/`; retain its supplied LICENSE. |
| Groq reasoning model | Hosted service; default `openai/gpt-oss-120b`. Record actual model names from evaluation usage and respect service/data terms. No Groq model weights are redistributed here. |
| User-supplied photos/PDFs | Not part of the organizer's official benchmark. Do not claim they are licensed public or synthetic data without confirming their provenance. |

The recommended VehiDE instructions are retained in `data/vehide/README.md`.
Recommendation does not establish that the current checkpoint was trained on
VehiDE. No external training dataset was downloaded or committed by this work.
The notebook URL is provenance information, not independent license verification.

Only synthetic data should be included in the judging demonstration. Keys stay
in ignored `.env` files; `.env.example` contains a placeholder. The live stages
send structured claim facts and relevant contract clauses to Groq. Avoid real
customer identifiers, plates, addresses and signatures in any public submission.

Before redistributing the checkpoint, retain the original notebook's license,
dataset links, applicable notices, exact version and permission for its outputs.
The unresolved checkpoint provenance must remain disclosed until verified.
