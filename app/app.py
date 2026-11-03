from flask import Flask

app = Flask(__name__)


@app.get("/")
def home():
    return "<!doctype html><html><body><h1>Hello from app-dev!</h1><p>Flask running in Docker.</p></body></html>"


@app.get("/health")
def health():
    return {"status": "ok"}
