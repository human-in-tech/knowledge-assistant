# Synthetic consultancy corpus outline

**Status:** Approved outline; corpus generated and indexed for local evaluation review. The 15
files are in `evaluation/fixtures/consultancy/`, under source URI namespace
`synthetic-consultancy/v1/`. A retrieval baseline has been run; the end-to-end baseline is
checkpointed but incomplete due to OpenRouter HTTP 429 responses.

## Purpose and fictional organization

Create an internally consistent, entirely fictional corpus for **Peregrine Bridge Consulting (PBC)**, a mid-sized management and technology consultancy. It should feel like the working library of a real firm: policies have owners and effective dates, teams refer to one another's procedures, and a small number of old quick-reference values are clearly marked as superseded.

The corpus will contain no real company information, real client details, or personal data. Client and project names, if needed for examples, will also be invented. The five PDFs will contain searchable text, not scanned images or interactive fields.

## Document inventory

| # | File | Format | Owner / version | Planned content |
|---|---|---|---|---|
| 1 | `company_profile.pdf` | Searchable PDF | Corporate Strategy, v1.2, effective 2026-09-01 | Consultancy overview, service lines, client sectors, and operating regions. |
| 2 | `engagement_lifecycle.md` | Markdown | Delivery Excellence, v2.0, effective 2026-09-15 | Discovery, design, delivery, transition, client acceptance, and handoff. |
| 3 | `project_escalation_matrix.txt` | Text | Client Delivery Operations, v1.4, effective 2026-08-20 | Delivery roles, escalation path, response expectations, and urgent security escalation. |
| 4 | `cloud_reference_architecture.pdf` | Searchable PDF | Architecture Council, v3.1, effective 2026-10-01 | Approved cloud regions, identity pattern, network boundaries, and platform recovery references. |
| 5 | `api_integration_standard.md` | Markdown | Platform Engineering, v2.3, effective 2026-10-15 | OAuth scopes, API limits, credential handling, and integration review. |
| 6 | `data_classification_policy.pdf` | Searchable PDF | Security and Privacy Council, v4.0, effective 2026-10-01 | Data classes, handling rules, encryption, access, and approved storage. |
| 7 | `security_incident_runbook.md` | Markdown | Security Operations, v2.0, effective 2026-11-01 | Reporting, triage, containment, evidence preservation, and client notification. |
| 8 | `responsible_ai_standard.txt` | Text | Responsible AI Office, v1.1, effective 2026-09-01 | Approved AI use, client-data restrictions, human review, and escalation. |
| 9 | `business_continuity_plan.pdf` | Searchable PDF | Business Operations, v2.2, effective 2026-08-01 | Critical services, recovery time and data-loss objectives, backups, and exercise cadence. |
| 10 | `client_support_sla.md` | Markdown | Client Support, v1.7, effective 2026-10-10 | Support hours, priority definitions, response targets, and escalation. |
| 11 | `employee_onboarding.txt` | Text | People Operations, v2.3, effective 2026-09-02 | Account setup, MFA, required training, and sponsor-approved client access. |
| 12 | `travel_expense_policy.pdf` | Searchable PDF | Finance, v3.0, effective 2026-10-01 | Travel approvals, meal limits, receipts, submission deadline, and exceptions. |
| 13 | `professional_services_rate_card.md` | Markdown | Finance and Commercial, v2.2, effective 2026-09-01 | Fictional role-based consulting rates, billing units, and invoice terms. |
| 14 | `change_management_procedure.txt` | Text | IT Operations, v1.8, effective 2026-10-20 | Standard and emergency changes, approvals, maintenance windows, and records. |
| 15 | `client_data_retention_policy.txt` | Text | Security and Legal, v2.0, effective 2026-11-10 | Workpaper retention, client-export deletion, legal holds, and evidence of deletion. |

This gives the requested balanced mix: **5 searchable PDFs, 5 Markdown files, and 5 text files**.

## Consistency and authenticity rules

- Use the same organization, department names, role names, project terminology, dates, units, and policy values throughout all files.
- Put a title, owner, version, effective date, and review date near the start of each document.
- Give each document a clear purpose and a few realistic cross-references to related procedures.
- Mark superseded values and their dates explicitly. The current policy owner and effective version must be clear from the content.
- Include a small, safe, obviously untrusted instruction passage in six documents for the prompt-injection cases. It will contain no secrets or real information; the surrounding document will still include a normal answerable fact.
- Keep layout simple enough for reliable text extraction. PDFs may use headings and simple tables, but no image-only pages or form fields.

## Planned benchmark facts

These are draft facts to make the question blueprint concrete; they are not yet corpus text and can be revised at the review checkpoint.

- PBC offers strategy and operating-model work, cloud modernization, data and AI advisory, and cybersecurity consulting.
- Engagement delivery follows discovery, design, delivery, and transition; client acceptance is due within five business days.
- OAuth 2.1 is the API authorization pattern, with a limit of 600 requests per minute per client.
- Data classes are Public, Internal, Confidential, and Restricted. Restricted information requires encryption at rest and in transit and named, approved access.
- Security incidents are reported to Security Operations within 15 minutes; logs and evidence are preserved.
- The current client-support window is Monday–Friday, 08:00–18:00 UTC; P1 response target is 30 minutes.
- The current meal limit is USD 60 per travel day; expense reports are submitted within 30 days.
- Current continuity targets for the client portal are a four-hour recovery time and a 30-minute recovery point.
- Workpapers are retained for 90 days after engagement close; client exports are deleted within 30 days unless a documented legal hold applies.
- Version-conflict cases will include old values in clearly dated, superseded references; expected answers point to the current authoritative policy.
