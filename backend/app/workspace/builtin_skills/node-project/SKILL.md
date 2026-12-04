---
name: Node.js project
description: Set up or extend a Node.js / JavaScript / TypeScript project: package.json, scripts, tests and how to run it
triggers: node, npm, package.json, javascript, typescript, express, new node project, yarn, pnpm
tags: node, javascript, typescript, setup, build
applies_to: node, typescript
---
## When to Use
Starting or extending a Node.js, JavaScript or TypeScript project, or making it runnable and testable.

## Procedure
1. Read package.json first (scripts, dependencies, type: module or commonjs) and match its style.
2. Keep scripts in package.json: `start`, `test`, and `build` where it applies. Tests must run with `npm test` from the folder that holds package.json.
3. Put source in `src/` and tests next to it or in `tests/`; use the test runner the project already has (mocha, jest or vitest), otherwise add one dev dependency and say which.
4. Install with `npm install`, run `npm test`, and fix what fails before reporting.

## Pitfalls
- Do not mix ES modules and CommonJS in one project.
- A test file that `require`s a package must be able to resolve it: install it in the same package.json.
- Never leave the `test` script as the `npm init` placeholder.

## Verification
`npm test` exits 0 and the start command runs.
