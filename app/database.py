"""Database models and runtime RDS credentials; secret values stay in memory."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import threading
import time
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, String, Text, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    due_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(16), default="work")
    priority: Mapped[str] = mapped_column(String(8), default="medium")
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def as_dict(self):
        return {"id": self.id, "title": self.title, "description": self.description,
                "due_date": self.due_date.isoformat(), "category": self.category,
                "priority": self.priority, "completed": self.completed}


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    title: Mapped[str] = mapped_column(String(100), default="Untitled note")
    body: Mapped[str] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(16), default="sage")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    def as_dict(self):
        return {"id": self.id, "title": self.title, "body": self.body, "color": self.color,
                "updated_at": self.updated_at.isoformat()}


class Setting(Base):
    __tablename__ = "workspace_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class RDSConnection:
    """Refresh cached credentials on expiry or a password rotation rejection."""
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.client = boto3.client("secretsmanager", region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
                                   config=Config(connect_timeout=3, read_timeout=5,
                                                 retries={"mode": "standard", "max_attempts": 1}))
        self.secret = None
        self.expires = 0
        self.lock = threading.Lock()

    def credentials(self, refresh=False):
        with self.lock:
            if refresh or self.secret is None or time.monotonic() >= self.expires:
                response = self.client.get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
                self.secret = json.loads(response["SecretString"])
                self.expires = time.monotonic() + 300
            return self.secret.copy()

    def __call__(self):
        import psycopg
        for attempt in range(2):
            secret = self.credentials(refresh=bool(attempt))
            try:
                return psycopg.connect(
                    host=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT", "5432")),
                    dbname=os.getenv("DB_NAME", "appdb"), user=secret["username"], password=secret["password"],
                    sslmode="verify-full", sslrootcert=os.environ["DB_SSLROOTCERT"],
                    connect_timeout=8, options="-c statement_timeout=10000")
            except psycopg.OperationalError as error:
                # libpq can omit SQLSTATE for connection-time password failures.
                if attempt or (error.sqlstate and not error.sqlstate.startswith("28")):
                    raise


def build_engine(config):
    if config.get("DATABASE_URL"):
        url = config["DATABASE_URL"]
        if config["APP_ENV"] == "production":
            raise ValueError("Production uses DB_HOST and DB_SECRET_ARN, not a credential-bearing DATABASE_URL")
        options = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            options["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                options["poolclass"] = StaticPool
        return create_engine(url, **options)
    if config["APP_ENV"] == "production":
        missing = [name for name in ("DB_HOST", "DB_SECRET_ARN", "DB_SSLROOTCERT") if not os.getenv(name)]
        if missing:
            raise ValueError("Missing production database configuration: " + ", ".join(missing))
        return create_engine("postgresql+psycopg://", creator=RDSConnection(), pool_pre_ping=True,
                             pool_size=2, max_overflow=2, pool_recycle=300)
    folder = Path(config["DATA_DIR"])
    folder.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{folder / 'daylight.sqlite3'}", pool_pre_ping=True)


def seed_demo(engine, timezone_name="Europe/Kyiv"):
    """Insert one starter workspace once; deleted examples never reappear."""
    today = datetime.now(ZoneInfo(timezone_name)).date()
    with Session(engine) as db, db.begin():
        if engine.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(73190423)"))
        if db.get(Setting, "demo_seed_v1"):
            return False
        examples = [
            ("Make a little space for the day", "Ten quiet minutes, a coffee, and a plan. That's enough to start.", 0, "wellbeing", "low", True),
            ("Sketch the new homepage", "Explore a few ideas before opening the design file.", 0, "work", "high", False),
            ("Pick up something fresh for dinner", "A few vegetables, good bread, maybe flowers.", 0, "personal", "medium", False),
            ("Go for a walk without your phone", "A small reset between the busy parts of the day.", 0, "wellbeing", "low", False),
            ("Send the project update", "Share what shipped, what we learned, and what's next.", 0, "work", "high", False),
            ("Read a chapter before bed", "A few pages count, too.", 0, "personal", "low", True),
            ("Plan a catch-up with a friend", "Make time for the people who make things lighter.", 2, "personal", "medium", False),
            ("Finish the first working prototype", "Keep it small. Make it real.", 3, "work", "high", False),
            ("Find a new weekend walking route", "Somewhere green, with a good coffee stop.", 5, "wellbeing", "low", False),
            ("Set one intention for next month", "Less rushing. More room for what matters.", 12, "personal", "medium", False),
        ]
        for title, description, offset, category, priority, completed in examples:
            db.add(Task(title=title, description=description, due_date=today + timedelta(days=offset),
                        category=category, priority=priority, completed=completed,
                        completed_at=utcnow() if completed else None))
        db.add_all([
            Note(title="A gentle reminder", body="You don't have to do everything today.\nJust the next right thing.", color="peach"),
            Note(title="Ideas for a slower weekend", body="Visit the little bookshop\nTry a new recipe\nTake the long way home", color="sage"),
            Note(title="Keep this close", body="Progress is showing up, even when it's a small step.", color="lavender"),
            Setting(key="demo_seed_v1", value="complete"),
        ])
    return True
