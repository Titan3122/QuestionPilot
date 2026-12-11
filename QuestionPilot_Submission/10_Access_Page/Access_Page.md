# QuestionPilot: access page

> Public copy for the Git repository: the passwords are left out on purpose. The copy in the submission package holds them.

## Live system

| Item | Value |
|---|---|
| Web address | https://d1498rl65iqd4z.cloudfront.net (open the site only through this CloudFront address; the S3 bucket is private and answers "Access denied" by design) |
| AWS region | us-east-1 |
| API contract (Swagger) | `11_Developer_Documentation/openapi.yaml`; view at https://editor.swagger.io |

## Accounts (one per user type)

| Type | Email | Password |
|---|---|---|
| Administrator (group `admin`) | shachar312@gmail.com | Given to the lecturer in the submission package only (never stored in Git) |
| User (group `user`) | reviewer@questionpilot.example | Given to the lecturer in the submission package only (never stored in Git) |

The administrator can manage documents, users and settings. The user can upload questionnaires, review answers and use the library. These two accounts were created by `deploy.sh` with permanent passwords, so the site does not ask to change them. If a password is lost, an administrator can reset it in the Cognito console (Users, Reset password).

## Source code

| Item | Value |
|---|---|
| Git repository | https://github.com/Titan3122/QuestionPilot |

## Suggested demo (5 minutes)

1. Sign in as the administrator and open **Documents**: the Northwind policies are READY.
2. Open **Questionnaires**, upload the Helios questionnaire and start it; watch the progress.
3. Sign in as the user, open **My tasks** and resolve a review; try an invalid input (an empty answer or a wrong file type) to see validation.
4. Download the answered workbook.
5. As administrator, upload the new version of the security policy and open **Answer library** with the OUTDATED filter.
