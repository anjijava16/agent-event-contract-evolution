"""Read-only view of the coordinator's review inbox."""

import io
import json

import fastavro
from psycopg_pool import ConnectionPool

FIELDS = ("planRevision", "agentRole", "decision", "confidence", "schemaVersion", "summary", "evidenceRefs")


class ReviewHistory:
    def __init__(self, dsn: str):
        self._pool = ConnectionPool(
            dsn, min_size=0, max_size=4, kwargs={"options": "-c default_transaction_read_only=on"}
        )

    def for_task(self, task_id: str) -> list[dict]:
        with self._pool.connection() as db:
            rows = db.execute(
                "SELECT writer_schema, payload FROM review_inbox WHERE join_key = %s ORDER BY seq DESC LIMIT 20",
                [task_id],
            ).fetchall()
        reviews = []
        for schema, payload in rows:
            value = fastavro.schemaless_reader(io.BytesIO(payload), json.loads(schema))
            # The join key is only where the event arrived. Show reviews that really belong to this task.
            if value["taskId"] == task_id:
                reviews.append({k: value[k] for k in FIELDS if k in value})
        return reviews
