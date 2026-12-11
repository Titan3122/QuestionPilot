# QuestionPilot: installation and test guide

This guide installs QuestionPilot on an **empty AWS account**, from your own computer, with one command. Plan about 30 minutes, of which roughly 15 are waiting for AWS.

## 1. What you need

| Requirement | Version | Check |
|---|---|---|
| AWS account with administrator rights | any | `aws sts get-caller-identity` |
| AWS CLI v2, configured (`aws configure`) | 2.x | `aws --version` |
| Terraform | 1.6 or newer | `terraform version` |
| Node.js and npm | 20 or newer | `node -v` |
| Python 3 with pip | 3.10 or newer | `python3 --version` |

The deployment region is **us-east-1** (the default). It must offer Amazon Bedrock.

### Amazon Bedrock models

Current AWS accounts enable Bedrock models automatically, so there is nothing to switch on. The system uses `amazon.titan-embed-text-v2:0` for embeddings and `us.amazon.nova-pro-v1:0` (Amazon Nova Pro) to write answers. Any model that supports the Bedrock Converse API works: to use another one, run `terraform apply -var llm_model_id=<model id>` in `infra`. Some new or free-plan accounts cannot use third-party models such as Anthropic Claude ("not available for this account"), which is why the default is an Amazon model. To check a model before deploying: `aws bedrock-runtime converse --region us-east-1 --model-id us.amazon.nova-pro-v1:0 --messages '[{"role":"user","content":[{"text":"Say hi"}]}]'`.

## 2. Install

```bash
cd 09_Source_Code
cp infra/terraform.tfvars.example infra/terraform.tfvars   # optional: set alert_email
scripts/deploy.sh you@example.com
```

`deploy.sh` does the following and stops at the first error:

1. Builds the Lambda package (`backend/build.sh`).
2. Creates the database with `scripts/provision_db.py` (an Aurora PostgreSQL cluster in *express configuration*, about 3 minutes). A script is used because AWS accounts on the **Free plan** can only create Aurora clusters this way and Terraform cannot yet. The script also creates the application user, enables the pgvector extension and the RDS Data API, and stores the password in Secrets Manager.
3. Runs `terraform init` and `terraform apply` (creates all other AWS resources, about 5 minutes).
4. Builds the web app and uploads it to S3, then clears the CloudFront cache.
5. Creates the first accounts and **prints their passwords once**. Copy them into the access page (folder 10).
6. Prints the site address, for example `https://d1234abcd.cloudfront.net`.

Re-running `deploy.sh` is safe: Terraform applies only differences and existing accounts are skipped.

### Using AWS CloudShell instead of your own computer

CloudShell works well, with two points:

1. Its home folder holds only 1 GB, and the Terraform AWS plugin alone needs about 700 MB. Always run this first in every new CloudShell session:
   ```bash
   export TF_DATA_DIR=/tmp/tfdata PATH=$PATH:~/bin
   ```
2. Install Terraform into `~/bin` (no sudo): download the Linux amd64 zip from releases.hashicorp.com, unzip it and move `terraform` to `~/bin`.

Upload the zip with **Actions, Upload file**, unzip it with `unzip QuestionPilot_Submission.zip -d qp`, and run `scripts/deploy.sh` from `qp/09_Source_Code`. The deployment keeps its state in `infra/terraform.tfstate` inside that folder, so do not delete the folder until you have run `scripts/destroy.sh`.

## 3. First sign-in and demo

1. Open the printed address and sign in as the admin with the printed password. The accounts created by `deploy.sh` already have permanent passwords, so the site does not ask for a new one. Accounts that an administrator creates later in the **Users** page get a temporary password and must choose their own at first sign-in.
2. The demo files are already in this package, in `demo_data/` (unzip the package on the computer whose browser you use, because the web page uploads files from that computer): `northwind_docs/` holds the company Northwind's policies and `helios_questionnaire/` a customer's 40-question questionnaire. To regenerate them (optional) run `pip install python-docx openpyxl` and then `python3 generate_demo_data.py` from inside the `demo_data` folder.
3. In **Documents**, upload the files in `northwind_docs/` and wait until each shows READY. Alternatively, from the deployment shell (e.g. CloudShell) run `python3 scripts/upload_demo_docs.py`, which uploads the same 6 files through the API and waits until they are READY (`--v2` uploads the updated policy for step 7). On a brand-new AWS account, Bedrock calls can be refused for the first hours with "Your account is currently being verified"; documents then show FAILED. Wait until AWS finishes the verification and upload them again.
4. In **Questionnaires**, upload `helios_questionnaire/Helios_Vendor_Security_Questionnaire.xlsx` and start it with the proposed columns. Alternatively, `python3 scripts/run_demo_questionnaire.py` runs it from the shell as the admin and prints each answer next to the expected outcome.
5. Expected result (see `helios_questionnaire/expected_outcomes.csv`): 24 clear questions are answered with sources, 7 partly covered questions get a lower confidence and a review task, and 9 questions that the documents do not cover (for example things Northwind never wrote down) are never invented: they arrive as review tasks with an empty draft.
6. Sign in as the normal user, resolve the review tasks in **My tasks**, then download the answered workbook.
7. Show the library re-check: upload `northwind_docs_v2/Information_Security_Policy.docx` (same file name, new content: logs kept 180 days instead of 90), or run `python3 scripts/upload_demo_docs.py --v2`. Only answers anchored to the changed sections are re-checked. A confident update (the log-retention answer) is applied automatically and appears in the answer's **History** in the Library; a less certain one arrives as a re-validate task with the AI's proposal, confidence and reason. The document's page lists the run: sections changed, answers re-checked, applied automatically, sent to review, tokens.
8. Show the section diff: run `python3 scripts/upload_demo_docs.py --v3` (or upload `northwind_docs_v3/Information_Security_Policy.docx`). In this version one section changes (vulnerability scans every day instead of every week), one section is removed (vendor management) and one changes only in spacing. Only the answers on the vulnerability section are sent to the model; the spacing change counts as unchanged.
9. Show duplicate detection: run `python3 scripts/run_demo_questionnaire.py --orion` (or upload `orion_questionnaire/Orion_Supplier_Security_Review.xlsx`). Four of its six questions reword questions already in the library; they are reused or merged instead of adding new library entries, and uncertain cases appear as **Possible duplicate** tasks. `python3 scripts/maintenance.py dedupe` then checks the whole library for near-duplicates and writes `dedupe_report.md` without changing anything (`--apply` turns the proposals into review tasks).

## 4. Update an existing installation

To deploy a newer version of the code to a system that is already running, replace the source folder with the new one (keep `infra/terraform.tfstate`) and run, from `09_Source_Code`:

```bash
scripts/update.sh                       # Lambda code, infrastructure and database schema changes, web app; data and accounts stay
python3 scripts/maintenance.py backfill # once, when upgrading from a version without the library re-check (section anchors)
```

In CloudShell, run `export TF_DATA_DIR=/tmp/tfdata PATH=$PATH:~/bin` first, as for the installation.

Library automation settings (admin, **Settings** page): *Library auto-apply threshold* (default 0.80, 0 to 1) decides which re-check and duplicate decisions are applied without a person; retiring an answer always needs a person. Each document can override it on the **Documents** page. *Duplicate check similarity* (default 0.80) and *Full re-check above changed share* (default 0.50) tune the duplicate search and the fallback to a full re-check.

## 5. Remove everything

```bash
scripts/destroy.sh      # asks you to type "destroy"
```

This deletes all resources and data. Check the AWS Billing console the next day to confirm nothing remains.

## 6. Tests

### Automatic tests (no AWS needed)

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest                 # 169 tests, about 30 seconds

cd ../frontend
npm install && npm test          # client validation
npm run build                    # production build must succeed
```

### Live checks after deployment

| # | Check | Expected |
|---|---|---|
| 1 | Open the site address | Login page loads over HTTPS |
| 2 | Call `https://<site>/api/me` without a token (for example with curl) | 401 |
| 3 | Sign in as the normal user and open `/users` | Redirected to the dashboard; the menu has no admin entries |
| 4 | Upload `notes.exe` as a document | Rejected with "Unsupported type" before upload |
| 5 | Upload a PDF as a questionnaire | Rejected: only .xlsx |
| 6 | Run the demo in section 3 | Results as described there |
| 7 | CloudWatch, Step Functions | Execution succeeded; no Lambda errors |

## 7. Troubleshooting

| Message or symptom | Cause and fix |
|---|---|
| `AccessDeniedException ... bedrock` in a Lambda log | Models not enabled; do the Bedrock step in section 1. |
| `FreeTierRestrictionError` when creating the database | Already handled: the database is created in express configuration, which Free-plan accounts allow. If you see this from Terraform, the old Terraform-managed database resource is still in your configuration. |
| `BucketAlreadyExists` | Change `name` in `terraform.tfvars`. |
| First request is slow after a quiet period | The database scales to zero when idle and needs a few seconds to wake. |
| Site shows the login page but sign-in fails with a configuration error | `config.json` is missing in the web bucket; run `terraform apply` again. |
| `no space left on device` in CloudShell | Home folder is full. Run `rm -rf infra/.terraform backend/build`, then `export TF_DATA_DIR=/tmp/tfdata` and run `scripts/deploy.sh` again. |
| `deploy.sh` says a tool is missing | Install it (section 1) and run it again. |
| Every document change re-checks all answers (mode FULL on the Documents page) | The old version has no section hashes (installed before the re-check feature): run `python3 scripts/maintenance.py backfill` once. FULL is also used on purpose when more than half the sections changed. |
| A re-check result was applied automatically but is wrong | Open the answer in the **Library**, then **History**, and choose **Revert to this** on the earlier version. Raise the threshold for that document if it should always be reviewed. |

## 8. Cost while running

The database is created with minimum capacity 0, so it pauses when idle and costs almost nothing then; the estimate in folder 06 assumes it is always on (worst case). Run `scripts/destroy.sh` when you no longer need the system.
