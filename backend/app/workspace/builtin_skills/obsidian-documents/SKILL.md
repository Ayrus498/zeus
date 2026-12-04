---
name: Obsidian documents
description: Write project documents in Obsidian-flavoured Markdown: properties, wikilinks, callouts, Mermaid diagrams and an index note
triggers: obsidian, wikilink, wikilinks, vault, frontmatter, callout, mermaid, knowledge base, design document, write the document, requirements document, notes
tags: docs, obsidian, markdown, notes
---
## When to Use
You write a document of the project (requirements, design, architecture, notes, test plan, deployment) or a note the user wants to read in Obsidian.

## Procedure
1. Begin with YAML properties between `---` lines: `title`, `tags` (a list, for example `[zeus, design]`), and `aliases` when the document has another name. Keep them plain `key: value` lines.
2. Link the project's other documents with wikilinks: `[[01-srs]]`, or with a label `[[03-hld|Architecture]]`: the file name without `.md`, no folders unless a pipeline lives in a sub-folder of `docs/` (then `[[name/01-srs]]`). Link to the thing, do not paste it again.
3. Mark what a reader must not miss with callouts: `> [!note] Assumption`, `> [!warning] Risk`, `> [!tip] Decision`, `> [!question] Open question`, `> [!success]` / `> [!failure]` for results. A callout is a block quote whose first line is `[!type] Title`.
4. Draw structure instead of describing it: a fenced block with the language `mermaid` (`flowchart LR`, `sequenceDiagram`, `erDiagram`, `classDiagram`). Keep each diagram small enough to read.
5. Use headings in order (one `#`, then `##`), tables for traceability (requirement → component → test), task lists `- [ ]` for work that is still open, and `#tags` only inside the text where they help.
6. End with a `## Related` section that links the documents this one comes from and the next ones. If the project has `docs/index.md`, link it.
7. Never use HTML, never put a wikilink to a file that does not exist, and write in plain sentences: the document must also read well as ordinary Markdown.

## Pitfalls
- Links with `.md`, absolute paths or spaces in the name do not resolve: use the file name as it is, without the extension.
- A heading level skipped, or a Mermaid block with a syntax error, shows as a broken page; check the diagram once.
- Properties that are not `key: value` (nested lists, tabs) break the properties panel: keep them flat.

## Verification
The file starts with properties, every `[[link]]` names a document that exists, every Mermaid block is closed, and the text reads well without Obsidian.
