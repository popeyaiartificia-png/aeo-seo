"""Postgres storage (Supabase in production). Set DATABASE_URL in .env or the environment to turn it on; without
it every store stays a JSON file in data/ exactly as before (tests and offline dev need nothing).

Each store document is split into one row per project ("AGENCY::PROJECT") plus a "_meta" row (see schema.sql),
so a save writes only the projects that changed and the AI views can join stores by project. On the first load
of an empty store, the matching data/*.json file is imported once.
"""
import json
import os
import threading
from pathlib import Path

HERE = Path(__file__).parent
META = "_meta"
_lock = threading.RLock()
_conn = None
_seen: dict[tuple[str, str], tuple[object, str]] = {}  # (store, key) -> (updated_at, json text) last read/written


def url() -> str:
    v = os.getenv("DATABASE_URL")
    if v is None:
        import server  # lazy: server imports the route modules, which import this one
        v = server.env_keys().get("DATABASE_URL", "")
    return v


def enabled() -> bool:
    return bool(url())


def _db():
    # ponytail: one shared connection behind a lock; switch to psycopg_pool if requests queue up here
    global _conn
    import psycopg
    if _conn is None or _conn.closed:
        # prepare_threshold=None: Supabase's transaction pooler (port 6543) cannot keep prepared statements
        _conn = psycopg.connect(url(), autocommit=True, prepare_threshold=None, connect_timeout=10)
        _conn.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
    return _conn


def _run(fn):
    with _lock:
        try:
            return fn(_db())
        except Exception as e:  # one retry on a dropped connection; anything else is a real error
            import psycopg
            if not isinstance(e, psycopg.OperationalError):
                raise
            global _conn
            _conn = None
            return fn(_db())


# ---------------------------------------------------------------- split / join


def _split(store: str, doc: dict) -> dict[str, object]:
    if store == "root":  # {agencies: [{..., projects: [...]}]}: one row per project, agencies keep the id order
        meta, rows = dict(doc), {}
        meta["agencies"] = []
        for a in doc.get("agencies") or []:
            projects = a.get("projects") or []
            meta["agencies"].append({**a, "projects": [p["id"] for p in projects]})
            rows.update({f"{a['id']}::{p['id']}": p for p in projects})
        return rows | {META: meta}
    rest = {k: v for k, v in doc.items() if k != "workspaces"}
    return dict(doc.get("workspaces") or {}) | {META: rest}


def _join(store: str, rows: dict[str, object]) -> dict | None:
    meta = rows.pop(META, None)
    if meta is None:
        return None
    if store == "root":
        for a in meta.get("agencies") or []:
            a["projects"] = [rows[f"{a['id']}::{pid}"] for pid in a.get("projects") or [] if f"{a['id']}::{pid}" in rows]
        return meta
    return meta | {"workspaces": rows} if store != "keys" else meta


# ---------------------------------------------------------------- load / save


def _text(v) -> str:
    return json.dumps(v, default=str, sort_keys=True)  # jsonb reorders keys, so compare a sorted form


def load(store: str, import_file: Path | None = None) -> dict | None:
    """The whole document for a store, or None if it has never been saved."""
    def q(c):
        stamps = dict(c.execute("select key, updated_at from app.documents where store = %s", (store,)).fetchall())
        stale = [k for k, t in stamps.items() if _seen.get((store, k), (None,))[0] != t]
        if stale:
            for k, t, data in c.execute(
                    "select key, updated_at, data::text from app.documents where store = %s and key = any(%s)",
                    (store, stale)).fetchall():
                _seen[(store, k)] = (t, _text(json.loads(data)))  # canonical, as save() compares
        for k in [k for (s, k) in _seen if s == store and k not in stamps]:
            del _seen[(store, k)]  # deleted by another process
        return {k: json.loads(_seen[(store, k)][1]) for k in stamps}
    rows = _run(q)
    if not rows and import_file and import_file.exists():
        doc = json.loads(import_file.read_text(encoding="utf-8"))
        save(store, doc)
        return doc
    return _join(store, rows)


def save(store: str, doc: dict) -> None:
    """Write the rows of this document that changed since this process last read or wrote them.
    Rows this process knew about and the document no longer has are deleted; rows it never saw are left alone,
    so one process can't delete a project another just added."""
    rows = {k: _text(v) for k, v in _split(store, doc).items()}

    def q(c):
        with c.transaction():
            for k, text in rows.items():
                if _seen.get((store, k), (None, None))[1] == text:
                    continue
                t = c.execute(
                    "insert into app.documents (store, key, data) values (%s, %s, %s::jsonb) "
                    "on conflict (store, key) do update set data = excluded.data, updated_at = now() "
                    "returning updated_at", (store, k, text)).fetchone()[0]
                _seen[(store, k)] = (t, text)
            gone = [k for (s, k) in list(_seen) if s == store and k not in rows]
            if gone:
                c.execute("delete from app.documents where store = %s and key = any(%s)", (store, gone))
                for k in gone:
                    del _seen[(store, k)]
    _run(q)


# ---------------------------------------------------------------- files (reports, snapshots, server keys)
# Named "<folder>/<file>" after their old data/ path. Without DATABASE_URL they stay on disk at that path.


def _fname(path: Path) -> str:
    return f"{path.parent.name}/{path.name}"


def fread(path: Path) -> bytes | None:
    if not enabled():
        return path.read_bytes() if path.exists() else None
    row = _run(lambda c: c.execute("select content from app.files where name = %s", (_fname(path),)).fetchone())
    return bytes(row[0]) if row else None


def fwrite(path: Path, data: bytes) -> None:
    if not enabled():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return
    _run(lambda c: c.execute(
        "insert into app.files (name, content) values (%s, %s) "
        "on conflict (name) do update set content = excluded.content, updated_at = now()", (_fname(path), data)))


def fget_or_create(path: Path, make) -> bytes:
    """A key that must never change once made: the first writer wins, every process reads the same bytes.
    With a database, an existing file at `path` is imported instead of making a new key."""
    if not enabled():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(make())
            except FileExistsError:
                pass
        return path.read_bytes()
    data = path.read_bytes() if path.exists() else make()
    return bytes(_run(lambda c: c.execute(
        "with ins as (insert into app.files (name, content) values (%s, %s) on conflict (name) do nothing returning content) "
        "select content from ins union all select content from app.files where name = %s limit 1",
        (_fname(path), data, _fname(path))).fetchone()[0]))


# ---------------------------------------------------------------- AI usage log (llm_gateway)


def usage_append(rec: dict) -> None:
    _run(lambda c: c.execute("insert into app.llm_usage (at, tenant, rec) values (%s, %s, %s::jsonb)",
                             (rec["at"], rec["tenant"], json.dumps(rec, default=str))))


def usage_prune(days: int = 400) -> None:
    """The usage report reads at most 400 days back; older rows are only cost."""
    _run(lambda c: c.execute("delete from app.llm_usage where at < now() - make_interval(days => %s)", (days,)))


def usage_rows(since: str, tenant: str | None = None) -> list[dict]:
    """Usage records at or after `since` (ISO time), oldest first; one workspace or all."""
    sql = "select rec::text from app.llm_usage where at >= %s" + (" and tenant = %s" if tenant else "") + " order by at, id"
    return [json.loads(t) for (t,) in _run(lambda c: c.execute(sql, (since, tenant) if tenant else (since,)).fetchall())]


def ai_context(project_key: str) -> dict:
    """Prompt-ready grounding for one project: brand facts, banned claims, keywords, posts, latest audits."""
    return _run(lambda c: c.execute("select app.ai_context(%s)", (project_key,)).fetchone()[0])
