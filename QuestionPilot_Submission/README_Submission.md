# QuestionPilot: submission package (Team G)

Folders 01 to 12 follow the lecturer's guidelines.

| Folder | Content |
|---|---|
| 01 | Project proposal (PDF) |
| 02 | Architecture diagram (A4 PDF and draw.io source) |
| 03 | Architecture explanation |
| 04 | UI design drawings and description |
| 05 | Numbered features and use cases (F-numbers are cited in the code) |
| 06 | Cost model, assumptions, Pricing Calculator link and PDF |
| 07 | User guide with screenshots |
| 08 | Administrator guide with screenshots |
| 09 | Source code, Terraform, scripts, tests, INSTALL.md |
| 10 | Access page (live address, accounts, Git link) |
| 11 | Developer documentation and OpenAPI file |
| 12 | Risk register and per-member mitigation and contingency plans |

## Status

- Deployed and tested end to end on AWS (us-east-1): live address in folder 10.
- Architecture diagram exported to PDF (folder 02).
- Git repository: https://github.com/Titan3122/QuestionPilot (public copy of the access page has no passwords).
- AWS Pricing Calculator estimate done: link and PDF in folder 06 (38.26 USD per month).

## Still to do before submitting

1. Put the two passwords into `10_Access_Page/Access_Page.md` (this copy only; never commit them to Git).
2. After deploying two-step sign-in: sign in once with each account, copy the setup key the site shows before entering the code, and put both keys into the same copy of `Access_Page.md` (never commit them to Git). If a key was not copied, use **Reset two-step** in **Users** (or the CLI command in `INSTALL.md`) and set the account up again.
3. Optional: replace the screenshots in 07 and 08 with ones from the live system.
