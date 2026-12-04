---
name: Change requests
description: Change a finished project safely: update the documents first, make the smallest change, run the tests again, and record it
triggers: change request, change, update, modify, new feature, add feature, extend, enhancement, continue development, iterate
tags: change, iterate
---
## When to Use
A finished or partly finished project has to change: a new feature, a different behaviour, an improvement.

## Procedure
1. Read the change and the documents it touches (requirements, design, notes) before any code.
2. Update the documents that the change makes wrong, and only those; keep every other line as it is.
3. Change the code as little as possible: reuse what exists, do not rewrite files that the change does not need.
4. Add or change a test for the new behaviour, then run the whole test suite, not just the new test.
5. Record the change in the changelog with what was touched and why.

## Pitfalls
- Do not mix unrelated clean-ups into the change.
- Do not leave the documents describing the old behaviour.

## Verification
The whole suite passes, the documents match the code, and the diff contains only what the change needs.
