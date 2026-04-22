from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from ..models import BatchJob, BatchStage, JobEvent, JobRun, JobStage


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_schema(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                create table if not exists jobs (
                    job_id text primary key,
                    status text not null,
                    updated_at text not null,
                    payload text not null
                )
                """
            )
            connection.execute(
                """
                create table if not exists events (
                    id integer primary key autoincrement,
                    job_id text not null,
                    created_at text not null,
                    stage text not null,
                    message text not null,
                    metadata text not null
                )
                """
            )
            connection.execute(
                """
                create table if not exists batches (
                    batch_id text primary key,
                    stage text not null,
                    updated_at text not null,
                    payload text not null
                )
                """
            )

    def save_job(self, job: JobRun) -> None:
        payload = json.dumps(job.model_dump(mode="json"), ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                insert into jobs (job_id, status, updated_at, payload)
                values (?, ?, ?, ?)
                on conflict(job_id) do update set
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    payload = excluded.payload
                """,
                (job.id, job.status.value, job.updated_at, payload),
            )

    def get_job(self, job_id: str) -> JobRun | None:
        with self._connect() as connection:
            row = connection.execute("select payload from jobs where job_id = ?", (job_id,)).fetchone()
        if not row:
            return None
        return JobRun.model_validate(json.loads(row["payload"]))

    def list_jobs(self, limit: int | None = 10) -> list[JobRun]:
        with self._connect() as connection:
            if limit is None:
                rows = connection.execute("select payload from jobs order by updated_at desc").fetchall()
            else:
                rows = connection.execute(
                    "select payload from jobs order by updated_at desc limit ?",
                    (limit,),
                ).fetchall()
        return [JobRun.model_validate(json.loads(row["payload"])) for row in rows]

    def append_event(self, job_id: str, event: JobEvent) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                insert into events (job_id, created_at, stage, message, metadata)
                values (?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    event.created_at,
                    event.stage.value,
                    event.message,
                    json.dumps(event.metadata, ensure_ascii=False),
                ),
            )

    def list_events(self, job_id: str) -> list[JobEvent]:
        with self._connect() as connection:
            rows = connection.execute(
                "select created_at, stage, message, metadata from events where job_id = ? order by id asc",
                (job_id,),
            ).fetchall()
        return [
            JobEvent(
                created_at=row["created_at"],
                stage=row["stage"],
                message=row["message"],
                metadata=json.loads(row["metadata"]),
            )
            for row in rows
        ]

    def save_batch(self, batch: BatchJob) -> None:
        payload = json.dumps(batch.model_dump(mode="json"), ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                insert into batches (batch_id, stage, updated_at, payload)
                values (?, ?, ?, ?)
                on conflict(batch_id) do update set
                    stage = excluded.stage,
                    updated_at = excluded.updated_at,
                    payload = excluded.payload
                """,
                (batch.id, batch.stage.value, batch.updated_at, payload),
            )

    def get_batch(self, batch_id: str) -> BatchJob | None:
        with self._connect() as connection:
            row = connection.execute("select payload from batches where batch_id = ?", (batch_id,)).fetchone()
        if not row:
            return None
        batch = BatchJob.model_validate(json.loads(row["payload"]))
        return self._refresh_batch(batch)

    def list_batches(self, limit: int | None = 20) -> list[BatchJob]:
        with self._connect() as connection:
            if limit is None:
                rows = connection.execute("select payload from batches order by updated_at desc").fetchall()
            else:
                rows = connection.execute(
                    "select payload from batches order by updated_at desc limit ?",
                    (limit,),
                ).fetchall()
        return [self._refresh_batch(BatchJob.model_validate(json.loads(row["payload"]))) for row in rows]

    def _refresh_batch(self, batch: BatchJob) -> BatchJob:
        updated_items = []
        saw_failed = False
        saw_active = False
        saw_done = False
        for item in batch.items:
            if item.job_id:
                job = self.get_job(item.job_id)
                if job:
                    item.status = job.current_stage
                    item.last_error = job.last_error
            if item.status == JobStage.FAILED:
                saw_failed = True
            elif item.status in {JobStage.DONE, JobStage.REVIEW_READY}:
                saw_done = True
            else:
                saw_active = True
            updated_items.append(item)
        batch.items = updated_items
        if saw_failed and saw_done:
            batch.stage = BatchStage.PARTIAL
        elif saw_failed and not saw_done and not saw_active:
            batch.stage = BatchStage.FAILED
        elif saw_active:
            batch.stage = BatchStage.RUNNING
        elif saw_done and not saw_failed:
            batch.stage = BatchStage.DONE
        else:
            batch.stage = BatchStage.QUEUED
        return batch
