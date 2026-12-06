# Portfolio Project setup — phases 1 and 2

This is the implementation handoff for the single private **Engineering Portfolio Development** GitHub Project. The repository remains public. This seed is based on the already-public issue backlog; never put confidential material or private scheduling notes here.

## Current status

- Project configuration and 177 issue classifications: implemented as [project-seed.json](project-seed.json).
- Repeatable bootstrap and bulk migration: implemented as [setup-portfolio-project.py](../scripts/setup-portfolio-project.py).
- Live account-level Project creation and import: not executed from the GitHub repository connector. Run the bootstrap from your own authenticated GitHub CLI.
- Views: script attempts to create named layouts and filters using GitHub GraphQL; grouping and roadmap date configuration require UI verification. No view creation or grouping has been verified live.
- Built-in workflow configuration: manual in the Project UI.
- Existing issue bodies, labels, and README remain unchanged. No publication is approved.

## 1. Authenticate and run

On Windows, use PowerShell. Install Python 3.9+ and GitHub CLI if needed:

```powershell
winget install --id GitHub.cli
gh auth login
gh auth refresh -s project
gh auth status
```

From a local clone of the repository (clone only if you do not already have it):

```powershell
gh repo clone Nickel85/Engineering-Portfolio
cd Engineering-Portfolio
python scripts/setup-portfolio-project.py
python scripts/setup-portfolio-project.py --apply
```

For an existing clone, pull the latest changes first. The first Python command validates the local seed without network requests. Review the seed before applying. The second command finds or creates the named project, makes it private, links the repository, creates missing fields, imports the existing issues, fills missing metadata, and attempts to create named views.

If multiple open projects share the title, rerun with `--project NUMBER` to select the intended one. If a matching project is closed, reopen it first; the default discovery checks open projects. If the view API is unavailable in your account, use `--skip-views` and configure views manually. If any operation fails, inspect the output, fix the problem, and rerun. Existing nonempty field values are preserved, except that freshly imported default status values are normalized. Existing field options are preserved, and missing options are appended. No existing issue is edited or closed. No content is published. Never paste authentication tokens into issues or scripts.

The bootstrap uses GitHub's CLI and GraphQL interface. It has not been executed against a live Project. API availability and permissions can vary. See [CLI Project documentation](https://cli.github.com/manual/gh_project) and [GraphQL Projects reference](https://docs.github.com/en/graphql/reference/projects).

## 2. Finalize Project views

Open the project URL printed by the bootstrap, or [your Projects page](https://github.com/users/Nickel85/projects).

Check Settings > Fields, especially the Status field. Desired options: Backlog, Ready, In Progress, Review, Complete. Extra built-in options (e.g., Todo or Done) are preserved to avoid clearing existing metadata. Migrate any items using the old options before removing those options manually, if desired.

In each view, select the layout, filter and group-by field shown below and save changes. The script can create views but the documented GraphQL view configuration does not expose grouping. Verify filters and visible columns. Rename or remove an unused default view only after reviewing it; the script never deletes views.

| View | Layout | Group / date | Filter |
|---|---|---|---|
| Command Center | Table | Status | All |
| Knowledge Library | Table | Discipline | Item Type = Investigation |
| Business Outcomes | Table | Business Outcome | Item Type = Investigation |
| Leadership Capabilities | Table | Leadership Capability | Item Type = Investigation |
| Applied Engineering | Table | Source Project | Item Type = Investigation |
| Evidence | Board | Evidence Maturity | Item Type = Investigation |
| Active Investigations | Board | Status | Item Type = Investigation; Status = Ready, In Progress, Review |
| Public Portfolio | Table | Public Release | Item Type = Investigation |
| Publication Pipeline | Board | Status | Item Type = Publication |
| Roadmap | Roadmap | Target Date | Items with dates as applicable |

The Public Portfolio view is an internal review queue, not a website export. The website must export only explicitly approved content and approved field values. Use stable topic IDs and public case-study URLs, not GitHub view URLs, for navigation.

## 3. Configure workflows

- Open Project > Workflows > Auto-add to project. Choose Nickel85/Engineering-Portfolio, filter `is:issue`, then save and turn on.
- Disable automatic archiving of closed items; completed investigations remain useful.
- Review status automations for closed and reopened issues. Closing an issue is not evidence of verification or publication approval. The two closed issues #54 and #58 were consolidated into #175.
- Create a new disposable issue only if you want to test auto-add; close it afterward and do not treat it as a portfolio investigation.

See [automatic item addition](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/adding-items-automatically) and [managing views](https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/managing-your-views).

## 4. Review migration

The 177 initial rows have one primary classification each. Business outcome, leadership capability and generalized source are recommendations based on issue descriptions, not verified claims about professional ability. The initial defaults are Investigation, Draft public release and No for Featured. No dates or URLs are fabricated. The issue's existing knowledge maturity is preserved.

Evidence maturity is conservative: #67 has preliminary measured results (Demonstrated), #175 and #176 have operational observations (Observed), the other 174 are Planned. No investigation is classified Verified. #54 and #58 are administratively complete/consolidated, not evidence-complete. Proposed forecasting #177 remains Planned. Evidence notes in the seed preserve relevant limitations.

The Project is authoritative after import; the JSON is a migration snapshot, not a second live database. Review source classification, especially ambiguous topics, and adjust Project fields as appropriate. Secondary classifications and cross-topic relationships are deferred until the data model and export contract are established.

## 5. Phase 1/2 acceptance checklist

- [ ] Exactly one intended private Project exists and links to the repository.
- [ ] All 15 custom fields and five desired status options exist.
- [ ] All ten named views exist and filters/groupings are correct.
- [ ] The Project contains all 177 seed investigations (including closed/consolidated issues).
- [ ] Every seed item has primary classification, knowledge and evidence maturity, priority, item type and release status; any preexisting nonempty values reviewed.
- [ ] Auto-add works and automatic archiving is disabled.
- [ ] No unreviewed content is approved; no private metadata is exposed on the website.
- [ ] Existing issue bodies and README remain intact.

Do not mark these live checks complete until the Project itself has been inspected.

## Remaining phases

| Phase | Deliverables | Exit criteria |
|---|---|---|
| 3 — Knowledge framework | Information model, stable IDs, investigation and publication issue forms, publication/disclosure policy, evidence and case study organization | New investigation and publication records follow a common traceable contract |
| 4 — Publication MVP | Three pilot investigations (#67, #32, #177), linked publication items, executive/program/engineering narratives, claim review, case-study URL strategy | One complete operational thread tested; proposed vs observed vs demonstrated claims clearly separated |
| 5 — Website integration | Versioned public data schema, authenticated read-only Project synchronization, explicit allowlisted export, navigation by outcome/capability/source/discipline, case studies and insights, private workspace access | Approved item appears in all applicable views; draft or withdrawn item cannot appear in export; stable URLs and no client credentials |
| 6 — Operating rhythm and automation | Classification assistance, publication opportunity discovery, review-before-publish workflow, evidence coverage and sustainability metrics, biweekly posting cadence | Human approval gates enforced, changes traceable, maintenance effort measured |

Phase 3 can be prepared while the account-level setup is being finished, but do not build the website integration until the Project metadata and pilot publishing contract are validated.
