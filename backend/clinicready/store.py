"""One JSON document per visitor workspace in SQLite, changed under a lock."""

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, folder: Path, keep: int):
        folder.mkdir(parents=True, exist_ok=True)
        self.keep, self.lock = keep, threading.Lock()
        self.db = sqlite3.connect(folder / "clinicready.db", check_same_thread=False)
        self.db.execute("create table if not exists workspace (id text primary key, doc text not null, touched integer not null)")

    def _tick(self) -> int:
        return self.db.execute("select coalesce(max(touched), 0) + 1 from workspace").fetchone()[0]

    def read(self, ident: str) -> dict | None:
        with self.lock:
            row = self.db.execute("select doc from workspace where id = ?", (ident,)).fetchone()
        return json.loads(row[0]) if row else None

    def _write(self, ident, doc):
        with self.db:
            self.db.execute(
                "insert into workspace values (?, ?, ?) on conflict(id) do update set doc = excluded.doc, touched = excluded.touched",
                (ident, json.dumps(doc), self._tick()),
            )

    def create(self, ident: str, doc: dict):
        with self.lock:
            self._write(ident, doc)
            with self.db:
                self.db.execute(
                    "delete from workspace where id not in (select id from workspace order by touched desc limit ?)", (self.keep,)
                )

    @contextmanager
    def change(self, ident: str):
        """Saves only if the block finishes, so a refused action leaves nothing behind."""
        with self.lock:
            row = self.db.execute("select doc from workspace where id = ?", (ident,)).fetchone()
            if not row:
                raise KeyError(ident)
            doc = json.loads(row[0])
            yield doc
            self._write(ident, doc)
