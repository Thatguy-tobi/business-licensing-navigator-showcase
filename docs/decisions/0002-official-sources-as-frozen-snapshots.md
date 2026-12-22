# ADR 0002: Use only official sources, saved as frozen snapshots

Status: Accepted
Date: 23 October 2026

## Context

The brief asks for 5 to 8 official public sources, summarised in our own words, with each
source's URL and the date it was read. The agent must never invent a policy, fee or status, and
must warn users that information may be out of date. Government pages change without notice,
and some block automated downloads.

## Decision

- Use only pages on Nigerian government domains (`.gov.ng`). Blogs and law-firm articles may be
  used to *find* official pages, never as sources.
- Save each source as a **frozen, dated snapshot** with `scripts/fetch_sources.py`: the raw file,
  extracted text (PDFs keep page markers), URL, time saved and a SHA-256 fingerprint in
  `data/snapshots/manifest.json`.
- When a site blocks scripts (the Tax ID portal shows a CAPTCHA), do not bypass it: save the page
  from a browser and import it with `fetch_sources.py --import`.

The final set is 11 pages from 8 publications by 7 regulators (CAC, NRS and JRB, NAFDAC, PCN,
NDPC, LIRS), listed in `sources.md`.

## Alternatives considered

- **Fetch pages live when the agent answers.** Rejected: answers would come from unreviewed text,
  and a slow or broken government site would break the demo.
- **Summarise from memory or secondary articles.** Rejected: unverifiable, and often out of date
  (several guides still describe the old FIRS TIN).
- **Bypass the CAPTCHA.** Rejected: not acceptable; a hand-saved copy gives the same content.

## Consequences

- Every fact can be traced to a fixed copy of the official page, down to the page number.
- Snapshots go stale over time. Re-fetching changes them, so it must be followed by the checks
  in ADR 0003. A freshness checker that compares live pages with snapshots is a possible extra.
- Three Tax ID pages (S3, S10, S11) must be re-saved by hand if they change.
- The raw PDFs include PCN guidelines marked "Confidential document, please do not photocopy",
  although PCN publishes them openly. If the repository is made public, leave the raw files out
  and rely on the fetch script.
