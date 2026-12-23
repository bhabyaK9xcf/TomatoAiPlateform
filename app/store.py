import json
import sqlite3
import threading
from datetime import datetime, timezone

class Store:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self._init()

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self):
        with self.lock, self._connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS traces (
              id TEXT PRIMARY KEY, created_at TEXT NOT NULL, team TEXT, model TEXT,
              provider TEXT, status TEXT, latency_ms REAL, input_tokens INTEGER,
              output_tokens INTEGER, cost_usd REAL, cache_hit INTEGER, error TEXT
            );
            CREATE TABLE IF NOT EXISTS prompts (
              name TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL,
              active INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
              PRIMARY KEY(name, version)
            );
            CREATE TABLE IF NOT EXISTS budget_events (
              id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
              cost_usd REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS eval_runs (
              id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL,
              score REAL, results TEXT
            );
            """)
            row = db.execute("SELECT 1 FROM prompts WHERE name='refund-resolution' LIMIT 1").fetchone()
            if not row:
                db.execute("INSERT INTO prompts VALUES(?,?,?,?,?)", (
                    "refund-resolution", 1,
                    "You are Tomato's refund-resolution assistant. Be concise, empathetic, and policy-aware. Never promise a refund until the refund tool confirms it. Explain the decision and next step.",
                    1, datetime.now(timezone.utc).isoformat()
                ))

    def add_trace(self, item: dict):
        with self.lock, self._connect() as db:
            db.execute("""INSERT OR REPLACE INTO traces
              (id,created_at,team,model,provider,status,latency_ms,input_tokens,output_tokens,cost_usd,cache_hit,error)
              VALUES(:id,:created_at,:team,:model,:provider,:status,:latency_ms,:input_tokens,:output_tokens,:cost_usd,:cache_hit,:error)""", item)
            if item.get("cost_usd", 0) > 0:
                db.execute("INSERT INTO budget_events(created_at,cost_usd) VALUES(?,?)",
                           (item["created_at"], item["cost_usd"]))

    def traces(self, limit=100):
        with self.lock, self._connect() as db:
            rows = db.execute("SELECT * FROM traces ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def spend_today(self):
        today = datetime.now(timezone.utc).date().isoformat()
        with self.lock, self._connect() as db:
            row = db.execute("SELECT COALESCE(SUM(cost_usd),0) AS total FROM budget_events WHERE substr(created_at,1,10)=?", (today,)).fetchone()
            return float(row["total"])

    def list_prompts(self):
        with self.lock, self._connect() as db:
            rows = db.execute("SELECT name,version,body,active,created_at FROM prompts ORDER BY name,version DESC").fetchall()
            return [dict(r) for r in rows]

    def get_active_prompt(self, name):
        with self.lock, self._connect() as db:
            row = db.execute("SELECT * FROM prompts WHERE name=? AND active=1 ORDER BY version DESC LIMIT 1", (name,)).fetchone()
            return dict(row) if row else None

    def save_prompt(self, name, body):
        with self.lock, self._connect() as db:
            version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM prompts WHERE name=?", (name,)).fetchone()[0]
            db.execute("UPDATE prompts SET active=0 WHERE name=?", (name,))
            db.execute("INSERT INTO prompts VALUES(?,?,?,?,?)", (
                name, version, body, 1, datetime.now(timezone.utc).isoformat()))
            return {"name": name, "version": version, "body": body, "active": 1}

    def save_eval(self, run_id, status, score=None, results=None):
        with self.lock, self._connect() as db:
            db.execute("INSERT OR REPLACE INTO eval_runs VALUES(?,?,?,?,?)", (
                run_id, datetime.now(timezone.utc).isoformat(), status, score,
                json.dumps(results or {})))
    def evals(self, limit=30):
        with self.lock, self._connect() as db:
            rows = db.execute("SELECT * FROM eval_runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return [{**dict(r), "results": json.loads(r["results"] or "{}")} for r in rows]
