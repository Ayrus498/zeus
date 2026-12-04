---
name: Refactoring
description: Restructure code without changing behaviour: rename, split, remove duplication
triggers: refactor, restructure, clean up, cleanup, rename, split, duplicate, simplify, reorganize
tags: refactor, quality
---
## When to Use
The user wants code cleaned up, simplified or reorganised, with the same behaviour.

## Procedure
1. Make sure there are tests for the behaviour; write them first if there are none.
2. Change one thing at a time and run the tests after each step.
3. Prefer small renames, extracted functions and removing duplication over rewrites.
4. Keep public names and behaviour unless the user asked to change them.

## Pitfalls
- Do not mix a refactor with a feature or a fix.
- Do not reformat whole files: it hides the real change.

## Verification
All tests pass before and after, and the diff is easy to read.
