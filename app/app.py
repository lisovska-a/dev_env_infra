"""Daylight: a small shared planner with a PostgreSQL-backed JSON API."""
from datetime import date, datetime
import os
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import click
from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, jsonify, render_template, request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from werkzeug.exceptions import HTTPException

from database import Base, Note, Task, build_engine, seed_demo, utcnow

CATEGORIES = {"work", "personal", "wellbeing"}
PRIORITIES = {"low", "medium", "high"}
COLORS = {"sage", "peach", "lavender", "butter"}


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(APP_ENV=os.getenv("APP_ENV", "local"), DATABASE_URL=os.getenv("DATABASE_URL"),
                      DATA_DIR=os.getenv("DATA_DIR", str(Path(app.instance_path))),
                      APP_TIMEZONE=os.getenv("APP_TIMEZONE", "Europe/Kyiv"),
                      SEED_DEMO_DATA=os.getenv("SEED_DEMO_DATA", "true").lower() == "true",
                      MAX_CONTENT_LENGTH=32 * 1024)
    if test_config:
        app.config.update(test_config)
    if app.config["APP_ENV"] not in {"local", "production", "test"}:
        raise ValueError("APP_ENV must be local, production, or test")
    engine = build_engine(app.config)
    app.extensions["database"] = engine
    if app.config["APP_ENV"] != "production":
        # RDS schema changes belong to the migration job, not web-process startup.
        Base.metadata.create_all(engine)
        if app.config["SEED_DEMO_DATA"]:
            seed_demo(engine, app.config["APP_TIMEZONE"])

    @app.cli.command("seed-demo")
    def seed_command():
        """Add sample tasks and notes once, if demo seeding is enabled."""
        if not app.config["SEED_DEMO_DATA"]:
            click.echo("Demo data is disabled.")
            return
        created = seed_demo(engine, app.config["APP_TIMEZONE"])
        click.echo("Starter tasks and notes created." if created else "Starter data was already added; nothing changed.")

    @app.before_request
    def check_mutation_origin():
        if request.path.startswith("/api/") and request.method in {"POST", "PATCH", "DELETE"}:
            origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and urlsplit(origin).netloc != request.host):
                return jsonify(error="This request must come from your workspace."), 403
            if request.method != "DELETE" and not request.is_json:
                return jsonify(error="Send a JSON request."), 415

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        if request.path.startswith("/api/") or request.path == "/ready":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(BotoCoreError)
    @app.errorhandler(ClientError)
    @app.errorhandler(SQLAlchemyError)
    def database_error(error):
        app.logger.warning("Database request failed (%s)", type(error).__name__)
        return jsonify(error="Your workspace is temporarily unavailable. Please try again."), 503

    @app.errorhandler(ValueError)
    def validation_error(error):
        return jsonify(error=str(error)), 422

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/health")
    def health():
        # Liveness remains independent of migrations and transient RDS outages.
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with Session(engine) as db:
            db.scalars(select(Task).limit(1)).first()
            db.scalars(select(Note).limit(1)).first()
        return {"status": "ok", "database": "connected"}

    @app.get("/api/workspace")
    def workspace():
        with Session(engine) as db:
            tasks = db.scalars(select(Task).order_by(Task.due_date, Task.id)).all()
            notes = db.scalars(select(Note).order_by(Note.updated_at.desc(), Note.id.desc())).all()
            return {"tasks": [task.as_dict() for task in tasks], "notes": [note.as_dict() for note in notes],
                    "today": datetime.now(ZoneInfo(app.config["APP_TIMEZONE"])).date().isoformat()}

    @app.post("/api/tasks")
    def create_task():
        values = task_values(request.get_json(), creating=True)
        with Session(engine) as db, db.begin():
            task = Task(**values)
            db.add(task)
            db.flush()
            result = task.as_dict()
        return result, 201

    @app.patch("/api/tasks/<int:task_id>")
    def update_task(task_id):
        values = task_values(request.get_json())
        with Session(engine) as db, db.begin():
            task = db.get(Task, task_id)
            if task is None:
                return jsonify(error="This task no longer exists."), 404
            for key, value in values.items():
                setattr(task, key, value)
            if "completed" in values:
                task.completed_at = utcnow() if values["completed"] else None
            db.flush()
            result = task.as_dict()
        return result

    @app.delete("/api/tasks/<int:task_id>")
    def delete_task(task_id):
        with Session(engine) as db, db.begin():
            task = db.get(Task, task_id)
            if task is None:
                return jsonify(error="This task no longer exists."), 404
            db.delete(task)
        return "", 204

    @app.post("/api/notes")
    def create_note():
        values = note_values(request.get_json(), creating=True)
        with Session(engine) as db, db.begin():
            note = Note(**values)
            db.add(note)
            db.flush()
            result = note.as_dict()
        return result, 201

    @app.patch("/api/notes/<int:note_id>")
    def update_note(note_id):
        values = note_values(request.get_json())
        with Session(engine) as db, db.begin():
            note = db.get(Note, note_id)
            if note is None:
                return jsonify(error="This note no longer exists."), 404
            for key, value in values.items():
                setattr(note, key, value)
            note.updated_at = utcnow()
            db.flush()
            result = note.as_dict()
        return result

    @app.delete("/api/notes/<int:note_id>")
    def delete_note(note_id):
        with Session(engine) as db, db.begin():
            note = db.get(Note, note_id)
            if note is None:
                return jsonify(error="This note no longer exists."), 404
            db.delete(note)
        return "", 204

    return app


def payload(data, allowed):
    if not isinstance(data, dict) or not data or set(data) - allowed:
        raise ValueError("Send the supported fields as a non-empty JSON object.")
    return data.copy()


def string_field(values, key, maximum, required=False):
    if key not in values:
        if required:
            raise ValueError(f"{key.replace('_', ' ').capitalize()} is required.")
        return
    value = values[key]
    if not isinstance(value, str) or (required and not value.strip()) or len(value.strip()) > maximum:
        raise ValueError(f"{key.capitalize()} must be {'1–' if required else 'at most '}{maximum} characters.")
    values[key] = value.strip()


def task_values(data, creating=False):
    values = payload(data, {"title", "description", "due_date", "category", "priority", "completed"})
    string_field(values, "title", 180, required=creating or "title" in values)
    string_field(values, "description", 1000)
    if creating and "due_date" not in values:
        raise ValueError("Choose a date for your task.")
    if "due_date" in values:
        try:
            parsed = date.fromisoformat(values["due_date"])
            if parsed.isoformat() != values["due_date"]:
                raise ValueError()
            values["due_date"] = parsed
        except (TypeError, ValueError):
            raise ValueError("Choose a valid date in YYYY-MM-DD format.") from None
    for key, choices in (("category", CATEGORIES), ("priority", PRIORITIES)):
        if key in values and (not isinstance(values[key], str) or values[key] not in choices):
            raise ValueError(f"Choose a valid {key}.")
    if "completed" in values and type(values["completed"]) is not bool:
        raise ValueError("Completed must be true or false.")
    if values.get("completed"):
        values["completed_at"] = utcnow()
    return values


def note_values(data, creating=False):
    values = payload(data, {"title", "body", "color"})
    string_field(values, "title", 100, required=creating or "title" in values)
    string_field(values, "body", 3000, required=creating or "body" in values)
    if "color" in values and (not isinstance(values["color"], str) or values["color"] not in COLORS):
        raise ValueError("Choose a valid note color.")
    return values


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")))
