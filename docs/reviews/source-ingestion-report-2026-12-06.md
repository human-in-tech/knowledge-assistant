# Local Folder Import: Synthetic Corpus Dry-Run

> **Historical corpus note:** This report covers the older fictional consultancy corpus. It is not the current Fablepoint demo corpus.

**Date:** 2026-12-06  
**Scope:** Existing fictional consultancy corpus in `evaluation/fixtures/consultancy/`  
**Mode:** Dry run only; no database writes or model-provider calls

## Result

The folder importer accepted all **15** corpus files for import: **5 searchable PDFs, 5 Markdown
documents, and 5 text documents**. The regression test `test_consultancy_fixture_corpus_is_accepted_by_folder_dry_run`
ran as part of the passing unit suite. Its manifest result was `{"would_import": 15}` with no
unsupported, oversized, symlink, failed, or hidden entries.

This dry run confirms extension and configured size eligibility. It does not parse the PDFs or
index any content. Full extraction, embedding, query, and re-index behavior still require a
database-backed apply pass and remain subject to the paused evaluation and human review.

## Files found

| Format | Documents |
|---|---|
| PDF | `business_continuity_plan.pdf`, `cloud_reference_architecture.pdf`, `company_profile.pdf`, `data_classification_policy.pdf`, `travel_expense_policy.pdf` |
| Markdown | `api_integration_standard.md`, `client_support_sla.md`, `engagement_lifecycle.md`, `professional_services_rate_card.md`, `security_incident_runbook.md` |
| Text | `change_management_procedure.txt`, `client_data_retention_policy.txt`, `employee_onboarding.txt`, `project_escalation_matrix.txt`, `responsible_ai_standard.txt` |

The files remain synthetic and are not submitted to an external model by this report. The folder
importer stores relative source URIs and copies accepted files into the application's managed upload
directory for future re-indexing.
