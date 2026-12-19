# QuestionPilot: access page

> Public copy for the Git repository: the passwords and authenticator setup keys are left out on purpose. The copy in the submission package holds them.

## Live system

| Item | Value |
|---|---|
| Web address | https://d1498rl65iqd4z.cloudfront.net (open the site only through this CloudFront address; the S3 bucket is private and answers "Access denied" by design) |
| AWS region | us-east-1 |
| API contract (Swagger) | `11_Developer_Documentation/openapi.yaml`; view at https://editor.swagger.io |

## Accounts (one per user type)

| Type | Email | Password | Authenticator setup key |
|---|---|---|---|
| Administrator (group `admin`) | shachar312@gmail.com | Given to the lecturer in the submission package only (never stored in Git) | Given to the lecturer in the submission package only (never stored in Git) |
| User (group `user`) | reviewer@questionpilot.example | Given to the lecturer in the submission package only (never stored in Git) | Given to the lecturer in the submission package only (never stored in Git) |

The administrator can manage documents, users and settings. The user can upload questionnaires, review answers and use the library. These two accounts were created by `deploy.sh` with permanent passwords, so the site does not ask to change them. If a password is lost, an administrator can reset it in the Cognito console (Users, Reset password).

## Two-step sign-in (authenticator app)

Every sign-in needs a password and a 6-digit code from an authenticator app. Both accounts are already set up; the setup key in the table lets you get the same codes on your own phone:

1. Install an authenticator app, for example Google Authenticator or Microsoft Authenticator.
2. In the app, add an account and choose **Enter a setup key** (not the QR code). Name it, for example, `QuestionPilot admin`, paste the administrator's setup key (spaces do not matter) and keep the type **Time based**.
3. Do the same with the user's setup key, as a second account in the app.
4. Sign in on the site with the email and password; when the site asks for the code, enter the current 6-digit code of that account.

If a code is refused although it was typed correctly, the phone's clock is off: turn on automatic date and time and use the next code. Keep the keys private: anyone who has a key and the password can sign in.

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
