"""Generates the synthetic demo data (reproducible).

Company A  "Northwind Analytics"  - the vendor. Its documents go into the QuestionPilot knowledge base.
Company B  "Helios Health Group"  - the customer. Its security questionnaire is uploaded to QuestionPilot.

Some questions are clearly answered by the documents, some only partly, and some are not covered at all.
Run:  python3 generate_demo_data.py   (needs python-docx, openpyxl; LibreOffice optional for the PDF)
"""
import csv
import os
import shutil
import subprocess

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "northwind_docs")
DOCS_V2 = os.path.join(HERE, "northwind_docs_v2")
QDIR = os.path.join(HERE, "helios_questionnaire")

SECURITY_POLICY = lambda log_days, review: [
    ("Northwind Analytics - Information Security Policy", None),
    ("Version " + ("2.0" if log_days == 180 else "1.0") + ". Owner: Chief Information Security Officer. Applies to all employees and contractors.", None),
    ("1. Encryption", "All customer data is encrypted at rest with AES-256 using keys managed in AWS Key Management Service (KMS). Keys are rotated automatically every 12 months. All data in transit is encrypted with TLS 1.2 or higher; older protocols are disabled."),
    ("2. Access control", "Multi-factor authentication (MFA) is mandatory for every employee on all production systems, the VPN and the company identity provider. Access follows the principle of least privilege. Access rights are reviewed " + review + ". Shared accounts are prohibited."),
    ("3. Passwords", "Passwords must be at least 14 characters long and are checked against lists of breached passwords. Employees must use the company password manager."),
    ("4. Logging and monitoring", f"Security-relevant logs from production systems are collected centrally and retained for {log_days} days. Alerts are reviewed by the on-call security engineer. Logs cannot be modified by administrators."),
    ("5. Vulnerability management", "Production systems and container images are scanned for vulnerabilities every week. Critical vulnerabilities are fixed within 7 days and high-severity vulnerabilities within 30 days. An independent external firm performs a penetration test of the platform once a year and the summary is available to customers under NDA."),
    ("6. Secure development", "All code changes require a peer review and pass automated tests and static analysis before release. Production data is never used in development or test environments."),
    ("7. Vendor management", "Suppliers with access to customer data go through a security assessment before onboarding and are reassessed every year."),
    ("8. Security awareness", "All employees complete security awareness training when they join and once a year after that. Phishing simulations run every quarter."),
]
INCIDENT = [
    ("Northwind Analytics - Incident Response Plan", None),
    ("Version 3.1. Owner: Head of Security Operations.", None),
    ("1. Phases", "Our incident response process has four phases: detection and triage, containment, eradication and recovery, and post-incident review."),
    ("2. Severity levels", "Incidents are classified as Severity 1 (confirmed data breach or full outage), Severity 2 (partial outage or suspected breach), or Severity 3 (minor). Severity 1 and 2 incidents are escalated to the incident commander immediately."),
    ("3. On-call", "A security engineer is on call 24 hours a day, 7 days a week, and responds to Severity 1 alerts within 15 minutes."),
    ("4. Customer notification", "Affected customers are notified without undue delay and in any case within 72 hours after we confirm a personal data breach. Notifications include what happened, the data affected and the steps taken."),
    ("5. Post-incident review", "A blameless post-incident review is held within 5 business days of every Severity 1 or 2 incident and the corrective actions are tracked to completion."),
    ("6. Testing", "The plan is tested with a tabletop exercise twice a year and reviewed after every Severity 1 incident."),
]
PRIVACY = """# Northwind Analytics - Data Protection and Privacy Policy

Version 2.2. Owner: Data Protection Officer.

## Our role
For customer content that is processed through the platform, Northwind Analytics acts as a **data processor** under the GDPR. The customer is the data controller. A Data Processing Agreement (DPA) with standard contractual clauses is part of every customer contract.

## Data Protection Officer
Northwind Analytics has appointed a Data Protection Officer. Contact: privacy@northwind.example.

## Data location
Customers choose where their data is stored when the account is created: the EU (AWS Frankfurt, eu-central-1) or the United States (AWS N. Virginia, us-east-1). Data is not moved between regions.

## Subprocessors
We use these subprocessors: Amazon Web Services (hosting), Stripe (payment processing, no customer content), Datadog (infrastructure monitoring, no customer content). Customers are told 30 days before a new subprocessor is added and may object.

## Retention and deletion
Customer data is deleted within 30 days after the contract ends. Backups are overwritten within a further 35 days. Customers can export their data in CSV or JSON at any time.

## Data subject requests
Requests from individuals (access, correction, deletion) are answered within 30 days.
"""
INFRA = """# Northwind Analytics - Infrastructure and Availability

## Hosting
The platform runs on Amazon Web Services in multiple Availability Zones. Application servers run in containers behind a load balancer and a web application firewall (AWS WAF). Production, staging and development are separate AWS accounts.

## Network
Databases are in private subnets and are not reachable from the internet. Administrative access requires the VPN and MFA. Network traffic between services is restricted by security groups.

## Availability
We commit to a monthly uptime of 99.9 percent in our service level agreement. Planned maintenance is announced 5 days in advance.

## Backup and disaster recovery
Databases are backed up automatically every day and continuously with point-in-time recovery. Backups are encrypted and kept for 35 days. Our recovery point objective (RPO) is 1 hour and our recovery time objective (RTO) is 4 hours. The disaster recovery plan is tested once a year by restoring the platform in a second AWS region.

## Capacity
Capacity scales automatically with load. Performance and error rates are monitored 24 hours a day.
"""
HR = """Northwind Analytics - Personnel Security Policy
Version 1.4

Hiring: Background checks are performed for all new employees before their start date, as far as local law allows.
Confidentiality: All employees sign a confidentiality agreement (NDA) as part of their employment contract.
Onboarding: Every new employee completes security awareness training within 30 days of joining.
Code of conduct: All employees accept the code of conduct and the acceptable use policy when they join and every year.
Offboarding: Access to all systems is removed within 24 hours after an employee leaves, and company devices are returned and wiped.
Disciplinary process: Violations of security policies can lead to disciplinary action up to termination.
"""
COMPLIANCE = """Northwind Analytics - Compliance Overview
Updated: October 2026

SOC 2 Type II: Northwind Analytics has a SOC 2 Type II report covering the security, availability and confidentiality criteria. The latest audit period is 1 January to 31 December 2025. The report is shared with customers under NDA.

ISO/IEC 27001: The information security management system is certified to ISO/IEC 27001:2022. The certificate is valid until October 2027.

GDPR: Northwind Analytics complies with the General Data Protection Regulation as a data processor.

Payment card data: Northwind Analytics does not store, process or transmit payment card data on its own systems. Card payments are handled by Stripe, which is PCI DSS certified. Northwind Analytics therefore has no PCI DSS certification of its own.

Health data: The platform is not designed for protected health information and Northwind Analytics does not sign HIPAA business associate agreements.
"""

# question, category, coverage (CLEAR / PARTIAL / NOT_COVERED), expected evidence (a phrase in the documents) or note
QUESTIONS = [
 ("Is customer data encrypted at rest? Please state the algorithm.", "Security", "CLEAR", "AES-256"),
 ("Is data encrypted while it travels over the network?", "Security", "CLEAR", "TLS 1.2"),
 ("Do you require multi-factor authentication for staff who access production?", "Security", "CLEAR", "mandatory for every employee"),
 ("What is the minimum password length that you enforce?", "Security", "CLEAR", "14 characters"),
 ("How often do you scan your systems for vulnerabilities?", "Security", "CLEAR", "every week"),
 ("Do you have an independent penetration test performed? How often?", "Security", "CLEAR", "once a year"),
 ("For how long do you keep security logs?", "Security", "CLEAR", "retained for 90 days"),
 ("Describe the phases of your incident response process.", "Security", "CLEAR", "four phases"),
 ("Within what time frame do you notify customers about a personal data breach?", "Privacy", "CLEAR", "72 hours"),
 ("Do you have a 24/7 on-call security function?", "Security", "CLEAR", "24 hours a day"),
 ("How often is your incident response plan tested?", "Security", "CLEAR", "twice a year"),
 ("Have you appointed a Data Protection Officer?", "Privacy", "CLEAR", "Data Protection Officer"),
 ("Which role do you have under the GDPR for our data?", "Privacy", "CLEAR", "data processor"),
 ("In which regions can our data be stored?", "Infrastructure", "CLEAR", "Frankfurt"),
 ("Please list your subprocessors.", "Privacy", "CLEAR", "Datadog"),
 ("What happens to our data when the contract ends?", "Privacy", "CLEAR", "within 30 days"),
 ("What are your recovery time and recovery point objectives?", "Infrastructure", "CLEAR", "RTO"),
 ("How long are backups retained, and are they encrypted?", "Infrastructure", "CLEAR", "35 days"),
 ("What uptime do you commit to in your SLA?", "Infrastructure", "CLEAR", "99.9 percent"),
 ("Do you hold a SOC 2 Type II report?", "Compliance", "CLEAR", "SOC 2 Type II"),
 ("Are you ISO 27001 certified?", "Compliance", "CLEAR", "ISO/IEC 27001"),
 ("Do all employees go through background checks?", "HR", "CLEAR", "Background checks"),
 ("How quickly is access removed when an employee leaves?", "HR", "CLEAR", "within 24 hours"),
 ("Do employees receive security awareness training?", "HR", "CLEAR", "security awareness training"),
 # partly covered: the documents say something related, but not what is asked
 ("Do you perform background checks on contractors and temporary staff?", "HR", "PARTIAL", "documents mention employees only"),
 ("How often must users change their passwords?", "Security", "PARTIAL", "documents give a length rule but no rotation period"),
 ("Is customer data physically protected in the data centers (guards, access control, CCTV)?", "Infrastructure", "PARTIAL", "documents name AWS hosting but no physical controls"),
 ("Describe how you separate customer data from each other (multi-tenancy).", "Security", "PARTIAL", "documents mention network and account separation only"),
 ("Do you have a documented business continuity plan, separate from disaster recovery?", "Infrastructure", "PARTIAL", "only disaster recovery is described"),
 ("Are you compliant with PCI DSS?", "Compliance", "PARTIAL", "documents say no own certification; Stripe is certified"),
 # not covered at all
 ("Do you have a HITRUST CSF certification?", "Compliance", "NOT_COVERED", "HITRUST"),
 ("Will you sign a HIPAA Business Associate Agreement?", "Compliance", "PARTIAL", "documents say no BAAs are signed"),
 ("Does your platform support single sign-on with SAML 2.0?", "Security", "NOT_COVERED", "SAML"),
 ("Do you support customer-managed encryption keys (BYOK)?", "Security", "NOT_COVERED", "BYOK"),
 ("Do you use hardware security modules (HSMs) to protect keys?", "Security", "NOT_COVERED", "HSM"),
 ("Do you run a bug bounty program?", "Security", "NOT_COVERED", "bug bounty"),
 ("What amount of cyber liability insurance do you carry?", "Legal", "NOT_COVERED", "insurance"),
 ("Is source code escrow available to customers?", "Legal", "NOT_COVERED", "escrow"),
 ("Who is the auditor of your SOC 2 report?", "Compliance", "NOT_COVERED", "auditor"),
 ("How many employees does your company have?", "HR", "NOT_COVERED", "headcount"),
]


def write_docx(path, blocks):
    d = Document()
    for head, body in blocks:
        if body is None:
            d.add_paragraph(head, style="Title" if head.startswith("Northwind") else None)
        else:
            d.add_heading(head, level=2)
            d.add_paragraph(body)
    d.save(path)


def main():
    for p in (DOCS, DOCS_V2, QDIR):
        shutil.rmtree(p, ignore_errors=True)
        os.makedirs(p)
    write_docx(os.path.join(DOCS, "Information_Security_Policy.docx"), SECURITY_POLICY(90, "every quarter"))
    write_docx(os.path.join(DOCS_V2, "Information_Security_Policy.docx"), SECURITY_POLICY(180, "every month"))
    tmp = os.path.join(HERE, "_incident.docx")
    write_docx(tmp, INCIDENT)
    try:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", DOCS, tmp], check=True, capture_output=True, timeout=120)
        os.replace(os.path.join(DOCS, "_incident.pdf"), os.path.join(DOCS, "Incident_Response_Plan.pdf"))
    except (OSError, subprocess.SubprocessError):
        shutil.copy(tmp, os.path.join(DOCS, "Incident_Response_Plan.docx"))  # fallback when LibreOffice is missing
    os.remove(tmp)
    for name, text in (("Data_Protection_and_Privacy_Policy.md", PRIVACY), ("Infrastructure_and_Availability.md", INFRA),
                       ("Personnel_Security_Policy.txt", HR), ("Compliance_Overview.txt", COMPLIANCE)):
        open(os.path.join(DOCS, name), "w", encoding="utf-8").write(text)

    wb = Workbook()
    ins = wb.active
    ins.title = "Instructions"
    ins["A1"] = "Helios Health Group - Vendor Security Assessment 2026"
    ins["A1"].font = Font(bold=True, size=14)
    ins["A3"] = "Please answer every question on the sheet 'Security Questionnaire' in the column 'Vendor Response'."
    ins["A4"] = "Return the completed workbook to vendor-risk@helios.example."
    ws = wb.create_sheet("Security Questionnaire")
    ws.append(["Helios Health Group - Vendor Security Assessment"])
    ws.append(["Ref", "Domain", "Question", "Vendor Response", "Comments"])
    for c in ws[2]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E79")
    for i, (q, cat, _cov, _ev) in enumerate(QUESTIONS, 1):
        ws.append([f"SEC-{i:03d}", cat, q, None, None])
    for col, w in zip("ABCDE", (10, 16, 80, 70, 30)):
        ws.column_dimensions[col].width = w
    for r in ws.iter_rows(min_row=3):
        r[2].alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(os.path.join(QDIR, "Helios_Vendor_Security_Questionnaire.xlsx"))
    with open(os.path.join(QDIR, "expected_outcomes.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref", "question", "expected_coverage", "evidence_or_note"])
        for i, (q, _c, cov, ev) in enumerate(QUESTIONS, 1):
            w.writerow([f"SEC-{i:03d}", q, cov, ev])
    print("written", len(QUESTIONS), "questions")


if __name__ == "__main__":
    main()
