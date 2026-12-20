import os
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from sqlalchemy import create_engine, Column, String, Integer, Text, DateTime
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
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)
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

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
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


def update_job(
    job_id: str,
    status: Optional[str] = None,
    progress: Optional[int] = None,
    llm_provider: Optional[str] = None,
    error_message: Optional[str] = None,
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
        if error_message is not None:
            job.error_message = error_message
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
