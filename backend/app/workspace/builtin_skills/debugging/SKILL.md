---
name: Debugging a failure
description: Find and fix the cause of an error, crash, failing test or wrong result
triggers: bug, fix, error, exception, traceback, crash, failing, fails, broken, not working, debug, stack trace
tags: fix, debug, error
---
## When to Use
Something fails: an exception, a failing test, a crash, or output that is wrong.

## Procedure
1. Reproduce it: run the exact command and read the full error, not just the last line.
2. Locate the failing line and read the code around it and what calls it.
3. Form one hypothesis, check it (print, a small run, a test), and only then change code.
4. Make the smallest change that fixes the cause, not the symptom.
5. Run the failing command again, then the test suite.

## Pitfalls
- Do not guess at several changes at once.
- Do not delete or weaken a test to get green.
- If the error mentions a missing module or file, check names and paths before anything else.

## Verification
The original failing command now succeeds and no other test broke.
