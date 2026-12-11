# QuestionPilot source code

Serverless application that answers customer security questionnaires from your own documents.

| Folder | Content |
|---|---|
| `backend/` | Python 3.12 Lambda functions (`src/lambdas`), shared code (`src/common`), SQL schema, tests, demo data generator |
| `frontend/` | React 18 and Vite web app |
| `demo_data/` | Generator for the synthetic company (Northwind) and the customer questionnaire (Helios) |
| `infra/` | Terraform for every AWS resource |
| `scripts/` | `deploy.sh` (install), `update.sh` (deploy a new version), `destroy.sh`, `seed.py`, `provision_db.py`, `maintenance.py` (anchor backfill, library duplicate report), `upload_demo_docs.py`, `run_demo_questionnaire.py` |
| `INSTALL.md` | Installation on a clean AWS account, demo script and tests |

API contract: `../11_Developer_Documentation/openapi.yaml` (Swagger/OpenAPI 3). Developer documentation: `../11_Developer_Documentation/`.

Code comments cite the feature numbers (F-nn) of `../05_Features_and_Use_Cases`.
