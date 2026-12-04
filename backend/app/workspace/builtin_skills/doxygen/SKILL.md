---
name: Doxygen comments
description: Document code with Doxygen comments (files, classes, functions, parameters, return values) and a Doxyfile
triggers: doxygen, doc comment, doc comments, code comments, comment the code, document the code, api documentation, document every function, implement the design, write the code, source code
tags: docs, comments, doxygen, code
applies_to: c, cpp, java, python, node, typescript, rust, dotnet
---
## When to Use
You are writing or changing source code: every file, class and function gets a Doxygen comment, so the API documentation can be generated.

## Procedure
1. Start each source file with a file block: `@file`, `@brief` (one line), and `@author` / `@date` only if known.
2. Put a Doxygen comment directly above every class, struct, enum, function and public constant. First line `@brief`, then a blank line and a short description when the name is not enough.
3. Document every parameter with `@param name description` (add `[in]`, `[out]` or `[in,out]` for C and C++), the result with `@return`, and what can fail with `@throws` (or `@retval` for C codes).
4. Use the comment style of the language:
   - C, C++, Java, JavaScript, TypeScript, C#: `/** ... */` with ` * @brief ...` lines (or `///` per line).
   - Python: a docstring whose first lines are `@brief ...`, then `@param name ...` and `@return ...`; use `##` blocks above module-level variables.
   - Rust: `///` lines with `@brief` ... or Markdown, both are read by Doxygen.
5. Link related things with `@see`, `@ref`, and note limits with `@note`, `@warning`, `@pre`, `@post`; add `@code ... @endcode` for a short usage example on public functions.
6. Add a `Doxyfile` at the project root if there is none: `PROJECT_NAME`, `INPUT = src`, `RECURSIVE = YES`, `OUTPUT_DIRECTORY = docs/api`, `GENERATE_LATEX = NO`, `EXTRACT_ALL = NO`, `WARN_IF_UNDOCUMENTED = YES`. Mention `doxygen Doxyfile` in the README or the coding notes.
7. If `doxygen` is installed, run it once and fix the warnings about undocumented items; if it is not, say so and do not claim it ran.

## Pitfalls
- The comment says what and why, not a copy of the code; keep it in step with the code when you change it.
- Do not document a parameter that does not exist or leave `TODO` text in a comment.
- Private helpers need a `@brief` too (one line is enough); tests may use short comments.

## Verification
Every function in src/ has `@brief`, all its `@param` names match its signature, and `doxygen Doxyfile` (when available) reports no undocumented members.
