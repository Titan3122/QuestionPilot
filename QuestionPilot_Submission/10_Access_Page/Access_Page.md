# QuestionPilot: access page

> Team G: fill in the values marked `<...>` after running `scripts/deploy.sh`, then convert this page to PDF or keep it as is.

## Live system

| Item | Value |
|---|---|
| Web address | `<https://xxxxxxxx.cloudfront.net>` (printed by deploy.sh as "Open:") |
| AWS region | us-east-1 |
| API contract (Swagger) | `11_Developer_Documentation/openapi.yaml`; view at https://editor.swagger.io |

## Accounts (one per user type)

| Type | Email | Password |
|---|---|---|
| Administrator (group `admin`) | `<admin email>` | `<printed once by deploy.sh>` |
| User (group `user`) | `<user email>` | `<printed once by deploy.sh>` |

The administrator can manage documents, users and settings. The user can upload questionnaires, review answers and use the library. On first sign-in the system asks for a new password; write the **new** password here if the lecturer needs to sign in.

## Source code

| Item | Value |
|---|---|
| Git repository | `<https://github.com/...>` |

## Suggested demo (5 minutes)

1. Sign in as the administrator and open **Documents**: the Northwind policies are READY.
2. Open **Questionnaires**, upload the Helios questionnaire and start it; watch the progress.
3. Sign in as the user, open **My tasks** and resolve a review; try an invalid input (an empty answer or a wrong file type) to see validation.
4. Download the answered workbook.
5. As administrator, upload the new version of the security policy and open **Answer library** with the OUTDATED filter.
