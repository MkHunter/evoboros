---
name: tdd
description: "Fix bugs and add behavior via focused test-driven development: write the smallest failing test first, confirm it fails for the right reason, implement the minimal fix, and re-run to verify. Use for bug fixes and verifiable feature units."
---

# TDD

1. **Understand the behavior**: Pin down intended behavior, current behavior, and the smallest observable reproduction.
2. **Choose the narrowest executable check**: Prefer an existing unit or integration test file in the same layer.
3. **Write the failing test first**: Encode intended contract/behavior—not internal implementation details.
4. **Run the new test before fixing**: Confirm it fails for the intended reason.
5. **Implement the minimal fix**: Keep changes tight and preserve surrounding contracts.
6. **Re-run regression + full verification**: Run the new test and `./.evoboros/scripts/verify.sh`.
