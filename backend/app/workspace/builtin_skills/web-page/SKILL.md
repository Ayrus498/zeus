---
name: Web page / front end
description: Build a web page or small front end with HTML, CSS and JavaScript
triggers: html, css, webpage, web page, website, landing page, frontend, front end, javascript page, ui, responsive
tags: web, html, css, frontend, ui
applies_to: web
---
## When to Use
The user asks for a web page, a landing page, a small web app or a UI.

## Procedure
1. Put it in the project root: `index.html`, `styles.css`, `script.js` (or one file for a tiny page).
2. Write semantic HTML, mobile-first responsive CSS, and no framework unless asked.
3. Make it work by opening index.html: relative links only, no build step needed.
4. Check the page in the Browser tool (it opens automatically) and fix what looks wrong.

## Pitfalls
- No external CDN dependencies unless the user wants them.
- Keep scripts free of inline secrets and `eval`.

## Verification
The page loads without console errors and works at narrow and wide widths.
