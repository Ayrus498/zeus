---
name: Writing tests
description: Write automated tests for code: what to cover, how to structure them and how to run them
triggers: test, tests, unit test, pytest, jest, mocha, coverage, write tests, add tests, test case
tags: test, testing, quality
---
## When to Use
The user asks for tests, test coverage, or a regression test for a bug.

## Procedure
1. Read the code under test and its public behaviour first.
2. One test per behaviour: a normal case, an edge case (empty, zero, large), and an error case.
3. Tests are independent: no shared state, no order dependence, no network or real clock unless needed.
4. For a bug, write the failing test first, then fix the code.
5. Run the suite and report the real result.

## Pitfalls
- A test that cannot fail proves nothing: check it fails when the code is wrong.
- Do not edit a test to make it pass unless the test itself contradicts the specification.

## Verification
The new tests fail without the change and pass with it.
