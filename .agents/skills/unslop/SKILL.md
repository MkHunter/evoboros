---
name: unslop
description: "Strip AI filler and vague phrasing from generated skills, documentation, PR descriptions, and reports while preserving concrete technical facts. Use before finalizing docs or generated skills."
---

# Unslop

Scan text and cut AI tells while preserving every concrete technical fact.

## Rules

1. Cut trailing `-ing` filler clauses that add no fact ("highlighting...", "ensuring...").
2. Delete vague attributions ("experts recommend", "best practices suggest"); name the source or remove.
3. Avoid filler buzzwords: *additionally, crucial, delve, enhance, foster, landscape, pivotal, showcase, testament, underscore, vibrant*.
4. Use direct verbs ("is", "has", "runs") instead of "serves as", "stands as", "boasts", "features".
5. Replace "not just X, but Y" with a direct statement.
6. Don't force lists into threes; use the exact number of items that carry real information.
7. Prefer concrete commands, file paths, and numbers over adjectives.
