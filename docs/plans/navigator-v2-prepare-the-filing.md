# Navigator v2: prepare the filing (plan)

Started 4 December 2026, on the `navigator-v2` branch. Decision record: ADR 0025.

## Goal

Today the Navigator advises: it says which registrations a business needs, in what order and why.
Version 2 also **prepares** the first one: it collects what the official form asks for, checks each
answer, lets the user approve every field, and walks them through the portal screen by screen. The
user still logs in, pays and submits; the Navigator never does.

Version 1 covers one filing only: **CAC business name registration**. It is the most common first
step and the simplest form. NAFDAC, PCN and state filings come later, on the same machinery.

## Sources

The existing CAC summary (from S1) says a business name needs the "CAC-BNo1" pre-registration form,
but the page does not list the form's fields. Two official CAC files were added as snapshots:

- **S21**, *Application to register business name* (the form, May 2024): every field the form asks for.
- **S22**, *Company Registration Portal (CRP) user guide*: name reservation and the six registration
  steps on the portal (CRP 3.0).

Every field in `knowledge/forms/cac_business_name.yaml` cites the page it comes from. A field not in
these sources is not asked for.

Note: S21's footnote says to email the scanned form to CAC, while S1 and S22 say registration now
runs end to end on the portal. The Navigator follows the portal (S22) and uses the form only for the
list of fields.

## Design

| Part | What it does | Where |
|---|---|---|
| Form definition | Each field: its label on the form, section, source page, portal step, kind, whether it is required, and whether it may be stored | `knowledge/forms/cac_business_name.yaml` |
| Filing logic | Validates answers, stores them encrypted, tracks which are missing, saved or approved, and forgets everything on request | `src/logic/filing.py` |
| Agent tools | `get_filing_form` (read), `save_filing_answers` and `forget_filing` (each asks for a yes first), `get_submission_steps` (read) | `src/agent/tools.py` |
| Review page | The user sees every field with where its value came from, and approves each one; only the user can approve, never the model | `frontend/src/pages/FilingPage.jsx`, `server/server.py` |
| Submission guide | The portal's steps from S22, with what to type at each one | review page and `get_submission_steps` |

### Rules kept in code

- **Fields the Navigator never stores.** The NIN and the identity number are typed by the user straight
  into the portal. The tools refuse them, and the model is told never to ask for them.
- **Encrypted at rest.** Answers are encrypted with a key from `.env` (`NAVIGATOR_PROFILE_KEY`). Without
  the key, nothing is saved.
- **A yes before saving, approval by the user.** Saving uses the same Strands interrupt as the checklist.
  Approving a field happens only on the review page; changing a value clears its approval.
- **Delete.** `forget_filing` (after a yes) and the review page remove every saved answer.
- **Uploads stay with the user.** The passport photograph, signature and means of identification are
  listed as things to have ready; the Navigator never receives them.

## Steps

1. Sources S21 and S22 added. **Done.**
2. Form definition with a citation per field. **Done.**
3. Filing logic: validation, encrypted storage, status, forget. **Done.**
4. Agent tools and prompt lines. **Done.**
5. Server endpoints and the review page (`/filing`). **Done.**
6. Submission guide from S22. **Done.**
7. Tests (no paid calls): 35 in `tests/test_filing.py` and `tests/test_filing_agent.py`. **Done.** A short live
   check on Haiku is still to do, once the cost is approved and the Neo4j instance is running again.
8. The filled official form. **Done (4 December 2026).** S21 has no fillable fields, so each field's
   box was taken from the form's own table cells (pdfplumber) and written into the form definition;
   `src/logic/filing_pdf.py` writes the approved answers into those boxes on CAC's PDF, in Noto Sans so
   Yoruba and Igbo letters print. A draft line marks a form not yet fully approved. 10 tests in
   `tests/test_filing_pdf.py`, including one that checks every box against the form.
9. Later: the company registration filing, and the NAFDAC, PCN and state filings.

## How it will be measured

- Field accuracy: 10 to 20 test profiles, typed in chat, compared with the forms filled by hand.
- How many test conversations reach a fully approved form without help.
- That the NIN or an identity number is never stored, even when the user offers it.

## Open questions

- ~~Page 1 of the form has a second address block with no heading.~~ Answered: its heading, "Address
  of Branch (if any)", is printed as an image, so the text snapshot missed it. The branch address is
  now an optional section. The portal guide does not mention it.
- The form asks for three name options, but the portal reserves one name at a time (S22 p.3–4). The
  Navigator keeps all three and uses them in order if a name is not available.
