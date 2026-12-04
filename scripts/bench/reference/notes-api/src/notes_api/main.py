"""Reference solution."""
import os
import sqlite3

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, field_validator

app = FastAPI()


def db() -> sqlite3.Connection:
    c = sqlite3.connect(os.environ.get("NOTES_DB", "notes.db"))
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL)")
    return c


class NoteIn(BaseModel):
    title: str
    body: str = ""

    @field_validator("title")
    @classmethod
    def ok(cls, v: str) -> str:
        if not v.strip() or len(v) > 100:
            raise ValueError("title must be 1 to 100 characters")
        return v


def row(r) -> dict:
    return {"id": r["id"], "title": r["title"], "body": r["body"]}


@app.post("/notes", status_code=201)
def create(n: NoteIn):
    with db() as c:
        cur = c.execute("INSERT INTO notes(title, body) VALUES (?, ?)", (n.title, n.body))
        return row(c.execute("SELECT * FROM notes WHERE id=?", (cur.lastrowid,)).fetchone())


@app.get("/notes/{note_id}")
def get(note_id: int):
    with db() as c:
        r = c.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    return row(r)


@app.get("/notes")
def listing(q: str | None = None):
    with db() as c:
        rows = c.execute("SELECT * FROM notes WHERE (? IS NULL OR lower(title) LIKE '%' || lower(?) || '%') ORDER BY id", (q, q)).fetchall()
    return [row(r) for r in rows]


@app.delete("/notes/{note_id}", status_code=204)
def delete(note_id: int):
    with db() as c:
        if c.execute("DELETE FROM notes WHERE id=?", (note_id,)).rowcount == 0:
            raise HTTPException(404)
    return Response(status_code=204)
