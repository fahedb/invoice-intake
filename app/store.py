import hashlib
from pathlib import Path

from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.extractor import Result
from app.models import FIELDS, Problem, Review
from app.reader import Document

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
COLUMNS = f"id, status, {', '.join(FIELDS)}, problems, source, filename, media_type, received_at, reviewed_at, review_note"


class NotAllowed(ValueError):
    pass


class Store:
    def __init__(self, url: str):
        self.pool = ConnectionPool(url, min_size=1, max_size=5, kwargs={"row_factory": dict_row}, open=True)
        with self.pool.connection() as db:
            db.execute(SCHEMA.read_text(encoding="utf-8"))

    def close(self) -> None:
        self.pool.close()

    def by_content(self, data: bytes) -> dict | None:
        with self.pool.connection() as db:
            return db.execute(f"SELECT {COLUMNS} FROM invoices WHERE sha256 = %s",
                              (hashlib.sha256(data).hexdigest(),)).fetchone()

    def add(self, filename: str, document: Document, result: Result,
            values: dict, problems: list[Problem]) -> dict:
        try:
            return self._insert(filename, document, result, values, problems)
        except errors.UniqueViolation as exc:
            if exc.diag.constraint_name != "invoices_one_approved":  # the same file arrived twice at once
                return self.by_content(document.data)
            duplicate = Problem(field="invoice_number", code="duplicate",
                                message="An approved invoice from this supplier already has this number.")
            return self._insert(filename, document, result, values, [*problems, duplicate])

    def _insert(self, filename, document, result, values, problems) -> dict:
        row = {**values, "status": "needs_review" if problems else "approved",
               "problems": Jsonb([p.model_dump() for p in problems]),
               "extraction": Jsonb(result.extraction.model_dump()), "source": result.source,
               "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
               "filename": filename, "media_type": document.media_type,
               "sha256": hashlib.sha256(document.data).hexdigest(), "document": document.data}
        with self.pool.connection() as db:
            return db.execute(
                f"INSERT INTO invoices ({', '.join(row)}) VALUES ({', '.join(f'%({k})s' for k in row)}) "
                f"RETURNING {COLUMNS}", row).fetchone()

    def list(self, status: str | None, limit: int) -> list[dict]:
        with self.pool.connection() as db:
            return db.execute(
                f"SELECT {COLUMNS} FROM invoices WHERE %(s)s::text IS NULL OR status = %(s)s "
                "ORDER BY received_at DESC, id DESC LIMIT %(n)s", {"s": status, "n": limit}).fetchall()

    def file(self, invoice_id: int) -> dict | None:
        with self.pool.connection() as db:
            return db.execute("SELECT document, media_type FROM invoices WHERE id = %s", (invoice_id,)).fetchone()

    def review(self, invoice_id: int, review: Review) -> dict | None:
        with self.pool.connection() as db:
            row = db.execute(f"SELECT {COLUMNS} FROM invoices WHERE id = %s FOR UPDATE", (invoice_id,)).fetchone()
            if row is None:
                return None
            if row["status"] != "needs_review":
                raise NotAllowed("This invoice was already decided.")
            values = {f: row[f] for f in FIELDS} | review.corrections.model_dump(exclude_none=True)
            if review.decision == "approve" and (missing := [f for f in FIELDS if values[f] in (None, "")]):
                raise NotAllowed(f"Fill in before approving: {', '.join(missing)}.")
            values |= {"status": "approved" if review.decision == "approve" else "rejected",
                       "review_note": review.note or None}
            try:
                return db.execute(
                    f"UPDATE invoices SET {', '.join(f'{k} = %({k})s' for k in values)}, reviewed_at = now() "
                    f"WHERE id = %(id)s RETURNING {COLUMNS}", {**values, "id": invoice_id}).fetchone()
            except errors.UniqueViolation as exc:
                raise NotAllowed("An approved invoice from this supplier already has this number.") from exc
