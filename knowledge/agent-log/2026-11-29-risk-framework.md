---
id: 2026-11-29-risk-framework
type: agent-log
title: "Write the three-pillar risk framework, its ADR and two PDF copies"
date: 2026-11-29
authors: [Claude]
owner: DarkEB1
status: draft
tags: [risk, portfolio]
related: [risk-framework, ADR-0018-risk-framework]
---

# Write the three-pillar risk framework, its ADR and two PDF copies

## Task

@DarkEB1 asked to work out the fund's risk framework in conversation, pillar by pillar, then to
write it up, bake it into a PDF with and without diagrams, and put both in the repo. No skill or
loop. The tool and the dashboard page are the next task.

## Decisions with justification

- Every rule in the document was agreed with @DarkEB1 in the conversation; the ADR's
  "Alternatives considered" records what was ruled out and why.
- The document is a context file, not a note: it is the standing rule, updated in place.
- The pillars are split over several `##` sections to keep each near the 400-word guide.
- The results statistic is written `Z`, because `z` is already the move in standard deviations in
  the confidence number.
- The PDFs were printed with headless Chrome from HTML generated out of the markdown by a
  throwaway script that is not in the repo (the container has no browser). After the document
  changes, the PDFs must be rebuilt or removed; the markdown is the source.
- The diagrams use two validated colours and direct labels, and no figures beyond the document.
- Work was done in a separate clone, because another session held the main checkout on
  `feat/backtest-drawdowns`.

## Review

The `reviewer` subagent held the first version. Fixed without changing a rule: the size is
floored at zero and is zero with no edge or no cushion; the half-Kelly, twice-Kelly and overlap
statements are marked as small-edge approximations; the loss ladder's reason is reworded; the
ADR's ticket list matches the document. Left for @DarkEB1 because they change a rule: the "edge
gone" row closes a winner once its gain reaches `EV` if `p` is never restated, and rounding
confidence down makes the first step fire on noise just after entry.

## Summary

Added the framework, ADR-0018 and the two PDFs. Not done: the `risk` tool and the dashboard page
(next PR), live monitoring (waits for the book tool, PR #21, and a private home for tickets), and
the values listed under "Still to be set", which the members have to choose.

## Files touched

- [knowledge/context/risk-framework.md](../context/risk-framework.md)
- [knowledge/decisions/ADR-0018-risk-framework.md](../decisions/ADR-0018-risk-framework.md)
- [assets/risk-framework/risk-framework.pdf](../../assets/risk-framework/risk-framework.pdf)
- [assets/risk-framework/risk-framework-diagrams.pdf](../../assets/risk-framework/risk-framework-diagrams.pdf)
- [knowledge/INDEX.md](../INDEX.md)

## Files relied on

- [knowledge/meetings/2026-11-15-fund-setup-trade-ideas-and-structure.md](../meetings/2026-11-15-fund-setup-trade-ideas-and-structure.md)
- [knowledge/meetings/2026-11-22-weekly-updates-and-goals.md](../meetings/2026-11-22-weekly-updates-and-goals.md)
- [knowledge/context/strategy.md](../context/strategy.md)
- [knowledge/AGENTS.md](../AGENTS.md)
- [knowledge/templates/context.md](../templates/context.md)
- [knowledge/templates/decision.md](../templates/decision.md)
- [knowledge/templates/agent-log.md](../templates/agent-log.md)
- [knowledge/context/tags.md](../context/tags.md)
- [dashboards/hub/README.md](../../dashboards/hub/README.md)
- [tools/AGENTS.md](../../tools/AGENTS.md)

## PR

[#25](https://github.com/DarkEB1/semi-systematic/pull/25)
