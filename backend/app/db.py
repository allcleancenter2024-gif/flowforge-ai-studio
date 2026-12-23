import os
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from sqlalchemy import create_engine, Column, String, Integer, Text, DateTime, inspect, text, event
from sqlalchemy.orm import declarative_base, sessionmaker

DATA_DIR = os.getenv("DATA_DIR", "/app/data")
DEFAULT_DB_PATH = os.path.join(DATA_DIR, "flowforge.db")


def _get_database_url() -> str:
    env_url = os.getenv("DATABASE_URL")
    if env_url:
        return env_url
    os.makedirs(DATA_DIR, exist_ok=True)
    return f"sqlite:///{DEFAULT_DB_PATH}"


DATABASE_URL = _get_database_url()
connect_args = {"check_same_thread": False, "timeout": 30.0} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA temp_store=MEMORY;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String(64), primary_key=True, index=True)
    filename = Column(String(512), nullable=False)
    status = Column(String(32), nullable=False, default="pending")
    progress = Column(Integer, nullable=False, default=0)
    llm_provider = Column(String(64), nullable=False, default="auto")
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    render_resolution = Column(String(16), nullable=True)
    retry_count = Column(Integer, nullable=False, default=0)
    worker_id = Column(String(64), nullable=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "render_resolution": self.render_resolution,
            "retry_count": self.retry_count,
            "worker_id": self.worker_id,
            "status": self.status,
            "progress": self.progress,
            "llm_provider": self.llm_provider,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def init_db() -> None:
    if DATABASE_URL.startswith("sqlite:///"):
        db_file = DATABASE_URL.replace("sqlite:///", "", 1)
        db_dir = os.path.dirname(db_file)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    # Additive migration preserves databases created by v1.2-v1.5.
    columns = {column["name"] for column in inspect(engine).get_columns("jobs")}
    with engine.begin() as connection:
        for name, definition in (("render_resolution", "VARCHAR(16)"),
                                 ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
                                 ("worker_id", "VARCHAR(64)")):
            if name not in columns:
                connection.execute(text(f"ALTER TABLE jobs ADD COLUMN {name} {definition}"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS idx_jobs_queue_claim ON jobs (status, render_resolution, updated_at)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS idx_jobs_created_desc ON jobs (created_at DESC)"))


def create_job(
    job_id: str,
    filename: str,
    status: str = "pending",
    progress: int = 0,
    llm_provider: str = "auto",
    error_message: Optional[str] = None,
) -> Dict[str, Any]:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            job = Job(
                id=job_id,
                filename=filename,
                status=status,
                progress=progress,
                llm_provider=llm_provider,
                error_message=error_message,
            )
            db.add(job)
        else:
            job.filename = filename
            job.status = status
            job.progress = progress
            job.llm_provider = llm_provider
            job.error_message = error_message
            job.updated_at = _utcnow()
        db.commit()
        db.refresh(job)
        return job.to_dict()


_UNSET = object()


def update_job(
    job_id: str,
    status: Optional[str] = None,
    progress: Optional[int] = None,
    llm_provider: Optional[str] = None,
    error_message=_UNSET,
    retry_count: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None:
            return None
        if status is not None:
            job.status = status
        if progress is not None:
            job.progress = max(0, min(100, int(progress)))
        if llm_provider is not None:
            job.llm_provider = llm_provider
        if error_message is not _UNSET:
            job.error_message = error_message
        if retry_count is not None:
            job.retry_count = retry_count
        job.updated_at = _utcnow()
        db.commit()
        db.refresh(job)
        return job.to_dict()


def list_jobs(limit: int = 50) -> List[Dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.query(Job).order_by(Job.created_at.desc()).limit(limit).all()
        return [r.to_dict() for r in rows]


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        return job.to_dict() if job else None


def enqueue_render(job_id: str, resolution: str) -> Dict[str, Any]:
    with SessionLocal() as db:
        count = db.query(Job).filter(Job.id == job_id, Job.status.notin_(["queued", "processing"])).update({
            Job.status: "queued", Job.progress: 0, Job.render_resolution: resolution,
            Job.retry_count: 0, Job.worker_id: None, Job.error_message: None, Job.updated_at: _utcnow(),
        }, synchronize_session=False)
        if not count:
            raise ValueError("Job missing or already queued/processing")
        db.commit()
    return get_job(job_id)


def claim_next_render(worker_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    for _ in range(5):
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.status == "queued", Job.render_resolution.isnot(None)).order_by(Job.updated_at).first()
            if job is None:
                return None
            job_id = job.id
            count = db.query(Job).filter(Job.id == job_id, Job.status == "queued").update({
                Job.status: "processing", Job.worker_id: worker_id, Job.updated_at: _utcnow(),
            }, synchronize_session=False)
            db.commit()
            if count:
                return get_job(job_id)
    return None


def recover_interrupted_renders(worker_id: Optional[str] = None) -> int:
    with SessionLocal() as db:
        query = db.query(Job).filter(Job.status == "processing", Job.render_resolution.isnot(None))
        if worker_id is not None:
            query = query.filter((Job.worker_id == worker_id) | (Job.worker_id.is_(None)))
        count = query.update({
            Job.status: "queued", Job.worker_id: None, Job.updated_at: _utcnow(),
        }, synchronize_session=False)
        db.commit()
        return int(count or 0)
