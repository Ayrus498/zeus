---
name: Git workflow
description: Use git well: inspect changes, write good commit messages, branches
triggers: git, commit, branch, merge, pull request, rebase, changelog, commit message, stash
tags: git, vcs
---
## When to Use
Committing, branching, or explaining what changed in a repository.

## Procedure
1. `git_status` and `git_diff` first: know exactly what is changing.
2. Commit messages: a short imperative first line (under 72 characters), a blank line, then why the change was made.
3. One logical change per commit; do not mix a refactor with a feature.
4. Never commit secrets, `.env` files or build output; check .gitignore.
5. Do not push or rewrite history unless asked.

## Pitfalls
- Commit and push need approval: say what will be committed before asking.

## Verification
`git status` is clean afterwards and the message explains why.
