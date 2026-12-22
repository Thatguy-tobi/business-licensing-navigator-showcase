# ADR 0025: Prepare the CAC business name filing, with the user approving every field

Status: Accepted (version 1, on the `navigator-v2` branch)
Date: 4 December 2026

## Context

The Navigator tells a founder which registrations they need, in what order and why, but the founder
still fills every form alone. Navigator v2 should do more of the work: prepare the first filing with
them. Three things make this riskier than advice:

- A wrong filing costs real fees and time, so every value must be checked, and the user must see and
  approve what will go on the form.
- A form asks for personal data. The Nigeria Data Protection Act applies, so the Navigator should hold
  as little as possible, protect what it holds, and delete it on request.
- Government portals have no public API for this, and steps such as logging in, one-time passwords
  and payment belong to the person.

The CAC summary (S1) names the business name form but does not list its fields. Two official CAC
files were added as snapshots: the form itself (S21) and the Company Registration Portal user guide
(S22).

## Decision

Version 1 prepares one filing, **CAC business name registration**, and stops at the portal: the user
logs in, pays and submits.

1. **The form is data, with a citation per field.** `knowledge/forms/cac_business_name.yaml` lists
   each field with its label on the form, the source page ([S21 p.1], [S21 p.2], [S22 p.5]), the
   portal step where it is typed, its kind and whether it is required. A test checks every S21 label
   against the saved text of the form. A field the sources do not show is not asked for.
2. **Code fills the form; the model only collects answers.** `src/logic/filing.py` checks each answer
   by kind (dates, email, phone, one of the 36 states or the FCT, the form's identity types) and
   reports problems in plain words for the agent to ask again.
3. **Never stored: the NIN and the identity number.** They are marked `store: false`. The tools refuse
   them, the tool log masks them, and the prompt tells the model never to ask for them. The user types
   them into the portal.
4. **Encrypted at rest, deleted on request.** Answers are encrypted with `NAVIGATOR_PROFILE_KEY` from
   `.env` (Fernet). Without the key nothing is saved. `forget_filing` and the Filing page delete every
   answer, each after a yes.
5. **A yes to save, and approval only by the user.** Saving goes through the same Strands interrupt as
   the checklist (ADR 0010), and the question lists every value. Approving a field happens only on
   the Filing page (`POST /api/filing/approve`); no tool can approve. A changed value loses its approval.
6. **The portal walkthrough comes from the official guide.** `get_submission_steps` and the Filing page
   give S22's steps in order, with the saved answers to type at each one.
7. **The filled official form (added 4 December 2026).** The Filing page downloads CAC's own PDF with
   the approved answers written in (`src/logic/filing_pdf.py`, `GET /api/filing/pdf`). S21 has no
   fillable fields, so each box was taken from the form's own table cells and stored in the form
   definition; a test checks every box against the form, and the form's sha256 is checked before
   filling, so a changed form is refused rather than filled in the wrong places. Only approved answers
   are written; until all are approved, page 1 says it is a draft. Text shrinks to fit (10 to 7 pt);
   anything that still does not fit is reported, never cut. The NIN, identity number, signature,
   photograph and date stay blank. Values are written in Noto Sans (SIL Open Font License, in
   `src/assets/fonts/`), which has every Yoruba and Igbo letter.

## Alternatives considered

- **Let the model write the form freely.** Fast to build, but a model can invent or reword a value,
  and nothing would tie each field to the official form. Rejected.
- **Store everything, including the NIN, to fill the portal completely.** More convenient, but it would
  hold the most sensitive identifier for no gain: the portal is where it is needed, and the user is
  there anyway. Rejected.
- **Submit for the user through browser automation.** It would need the user's portal password, their
  one-time passwords and their payment, and it breaks whenever the portal changes. Left for a later
  decision, if ever, and only with a partner allowed to file for others.
- **Draw a new form of our own instead of filling CAC's.** Simpler layout, but the user would get a
  document CAC never issued. Filling CAC's own form (decision 7) keeps the official layout.
- **Use a system font such as Arial.** It would work only on Windows, Arial may not be bundled with the
  repo, and it may lack letters such as ṣ. Noto Sans is free to include and covers them.

## Consequences

- The agent has 18 tools. Two more change data and ask first: `save_filing_answers` and `forget_filing`.
- If a user types their NIN into the chat anyway, it stays in that conversation's history (the
  transcript and the agent's session files), though not in the form store or the tool log. The
  prompt tells the model not to ask for it; masking it in the history is not done yet.
- Losing `NAVIGATOR_PROFILE_KEY` makes saved answers unreadable; they are then treated as missing.
- The form is from May 2024 and the portal guide from CRP 3.0. When CAC changes either, the snapshot
  and `cac_business_name.yaml` must be updated together.

Plan and open questions: `docs/plans/navigator-v2-prepare-the-filing.md`.
