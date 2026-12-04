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

### Enable the Bedrock models (once per account, about 2 minutes)

1. Open the AWS console, region **us-east-1**, service **Amazon Bedrock**, **Model access**.
2. Request access to **Titan Text Embeddings V2** (Amazon) and **Claude Haiku 5.5** (Anthropic). Access is usually granted at once.

Without this step documents cannot be indexed and answers cannot be written.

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

1. Open the printed address and sign in as the admin. Choose a new password when asked.
2. Create the demo documents: `python3 demo_data/generate_demo_data.py`. It writes `demo_data/northwind_docs/` (the company Northwind's policies) and `helios_questionnaire/` (a customer's 40-question questionnaire).
3. In **Documents**, upload the files in `northwind_docs/` and wait until each shows READY.
4. In **Questionnaires**, upload `helios_questionnaire/Helios_Vendor_Security_Questionnaire.xlsx` and start it with the proposed columns.
5. Expected result (see `helios_questionnaire/expected_outcomes.csv`): 24 clear questions are answered with sources, 7 partly covered questions get a lower confidence and a review task, and 9 questions that the documents do not cover (for example things Northwind never wrote down) are never invented: they arrive as review tasks with an empty draft.
6. Sign in as the normal user, resolve the review tasks in **My tasks**, then download the answered workbook.
7. Show outdated detection: upload `northwind_docs_v2/Information_Security_Policy.docx` (same file name, new content: logs kept 180 days instead of 90). The library answer for log retention becomes OUTDATED and a re-validate task appears.

## 4. Remove everything

```bash
scripts/destroy.sh      # asks you to type "destroy"
```

This deletes all resources and data. Check the AWS Billing console the next day to confirm nothing remains.

## 5. Tests

### Automatic tests (no AWS needed)

```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest                 # 130+ tests, about 30 seconds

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

## 6. Troubleshooting

| Message or symptom | Cause and fix |
|---|---|
| `AccessDeniedException ... bedrock` in a Lambda log | Models not enabled; do the Bedrock step in section 1. |
| `FreeTierRestrictionError` when creating the database | Already handled: the database is created in express configuration, which Free-plan accounts allow. If you see this from Terraform, the old Terraform-managed database resource is still in your configuration. |
| `BucketAlreadyExists` | Change `name` in `terraform.tfvars`. |
| First request is slow after a quiet period | The database scales to zero when idle and needs a few seconds to wake. |
| Site shows the login page but sign-in fails with a configuration error | `config.json` is missing in the web bucket; run `terraform apply` again. |
| `no space left on device` in CloudShell | Home folder is full. Run `rm -rf infra/.terraform backend/build`, then `export TF_DATA_DIR=/tmp/tfdata` and run `scripts/deploy.sh` again. |
| `deploy.sh` says a tool is missing | Install it (section 1) and run it again. |

## 7. Cost while running

The database is created with minimum capacity 0, so it pauses when idle and costs almost nothing then; the estimate in folder 06 assumes it is always on (worst case). Run `scripts/destroy.sh` when you no longer need the system.
