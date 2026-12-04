---
name: Code review
description: Review code or a diff for bugs, security problems, unclear code and missing tests
triggers: review, code review, audit, check my code, look over, pull request, pr review, diff
tags: review, quality, security
---
## When to Use
The user asks for a review of code, a file or a change.

## Procedure
1. Read the whole change and what it touches; use git_diff when there is one.
2. Check in this order: correctness (does it do what is intended, edge cases), security (input handling, paths, secrets, commands), error handling, clarity, tests.
3. Report findings by importance, each with the file and line and a concrete fix.
4. Say what is good in a sentence, and what you could not verify.

## Pitfalls
- Do not rewrite code the user only asked to have reviewed.
- Do not report style preferences as bugs.

## Verification
Every finding names a location and a fix.
