Build a small command-line tool in ONE file, `src/wordstat.py` (Python 3, standard library only; the code of a project goes in `src/`).

Usage: `python3 src/wordstat.py FILE [--top N] [--json]`

- It reads the text file FILE and counts words. A word is a run of letters and apostrophes, compared in lower case (`The` and `the` are the same word; `don't` is one word).
- It prints the N most frequent words (N defaults to 5), one per line as `word count` (a single space between them). Words with the same count are ordered alphabetically.
- With `--json` it prints a JSON list instead, for example `[{"word": "the", "count": 3}]`, in the same order.
- `main(argv: list[str]) -> int` is importable as `wordstat` (the `src/` folder is on the import path); it returns 0 on success. If FILE does not exist it prints a message containing the file name to stderr and returns 2. If `--top` is not a positive integer it returns 2.
- An empty file prints nothing and returns 0.

Acceptance: every behaviour above works, including when called as `from wordstat import main`.
