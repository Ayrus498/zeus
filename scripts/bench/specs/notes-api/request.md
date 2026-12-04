Build a small REST service with FastAPI and SQLite (the `sqlite3` module). The application object is `app` in `src/notes_api/main.py` (create `src/notes_api/__init__.py` too; `src/` is on the import path, so it is imported as `notes_api.main`). The database file is the path in the environment variable `NOTES_DB` (read when a request is handled, default `notes.db`); create the table on first use.

Endpoints (JSON):
- `POST /notes` with `{"title": str, "body": str}` creates a note and answers `201` with `{"id": int, "title": ..., "body": ...}`. `title` must be 1 to 100 characters (after trimming spaces it must not be empty); otherwise answer `422`. `body` defaults to an empty string.
- `GET /notes/{id}` answers `200` with the note, or `404`.
- `GET /notes` answers `200` with a list of all notes ordered by id; the optional query `q` keeps only the notes whose title contains `q` (case-insensitive).
- `DELETE /notes/{id}` answers `204` and removes the note, or `404`.

Dependencies go in `requirements.txt`. Acceptance: every endpoint and status code above, with a fresh database per `NOTES_DB`.
