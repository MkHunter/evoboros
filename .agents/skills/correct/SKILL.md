---
name: correct
description: "Find mistakes agents repeat in this repo and make each class structurally impossible. Try architecture/scripts first, then types, then a lint/rubric naming the fix, then a regression test, and docs/prose last. Use when a mistake happens twice."
---

# Correct

Eliminate recurring agent mistakes at the highest durable layer so future runs cannot repeat them.

## Find Mistake Classes

1. Inspect `.evoboros/experience/mistake_classes.json`, recent reverts, PR review comments, and `.evoboros/traces/raw/`.
2. Group failures into classes. Act once a class has occurred **twice**.

## Structural Fix Hierarchy (Highest Layer First)

1. **Architecture / Script / Tooling**: Give each state one owner and each task one supported script. Hide internals and delete dead legacy paths an agent might copy.
2. **Types / Schemas**: Make the invalid state unrepresentable at parse or compile time.
3. **Linter / Atomic Verification Rubric**: Add a fast check to `.evoboros/rubrics/default.json` or repo linter whose error message names the exact file, function, or fix to use.
4. **Regression Test**: Add the narrowest test reproducing the failure (`tdd`).
5. **Skill / `AGENTS.md` Prose** *(last resort)*: Only when no deterministic check can encode the rule.

## Prove the Guard Works

Confirm the new check fails against the real past mistake and passes after the fix before closing the loop.
