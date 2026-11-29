"""Source-only candidate: incremental Home catalog projection in existing SQLite DB.
No runtime integration, no implicit migration, no file/network access.
Caller owns the database connection and must authorize mutation.
"""
import json
import re
from contextlib import contextmanager

@contextmanager
def _transaction(db, *, write=False):
    if db.in_transaction:
        raise RuntimeError("projection requires explicit transaction ownership")
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise

def install(db):
    # Explicit migration step only. Never called by GET or automatically.
    with _transaction(db,write=True):
        db.execute("""CREATE TABLE IF NOT EXISTS home_catalog_projection (
            history_id TEXT PRIMARY KEY, payload TEXT NOT NULL, hidden INTEGER NOT NULL,
            sort_at INTEGER NOT NULL, viewed_at INTEGER NOT NULL, added_at INTEGER NOT NULL,
            title_key TEXT NOT NULL, original_title_key TEXT NOT NULL, revision INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS home_catalog_changes (
            revision INTEGER PRIMARY KEY AUTOINCREMENT, history_id TEXT NOT NULL,
            operation TEXT NOT NULL CHECK(operation IN ('upsert','delete')), payload TEXT)""")
        db.execute("""CREATE INDEX IF NOT EXISTS home_catalog_projection_order
            ON home_catalog_projection(sort_at DESC,viewed_at DESC,added_at DESC,title_key,history_id)""")
        db.execute("""CREATE INDEX IF NOT EXISTS home_catalog_changes_identity
            ON home_catalog_changes(history_id,revision DESC)""")

def _require_clean(db):
    if db.execute("SELECT 1 FROM home_catalog_write_intent WHERE slot=1").fetchone():
        raise RuntimeError("catalog mutation pending; reconcile before reading")

def _revision(db):
    return int(db.execute("SELECT COALESCE(MAX(revision),0) FROM home_catalog_changes").fetchone()[0])

def _id(hid):
    if not isinstance(hid,str) or not re.fullmatch(r"[a-f0-9]{16}",hid):
        raise ValueError("invalid canonical history identity")
    return hid

def _row(item):
    hid=_id(item.get("history_id"))
    payload=json.dumps(item,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    viewed=int(item.get("last_viewed_at") or 0)
    added=int(item.get("added_at") or 0)
    return (hid,payload,int(bool(item.get("hidden"))),max(viewed,added),viewed,added,
            str(item.get("title") or "").casefold(),str(item.get("original_title") or "").casefold())

def apply(db, *, upserts=(), deletes=(), expected_revision, explicit_readd=()):
    # Atomic per-work projection changes. No change event for identical card.
    rows=[_row(item) for item in upserts]
    removals=[_id(hid) for hid in deletes]
    ids=[row[0] for row in rows]+removals
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate identity in change batch")
    readd={_id(hid) for hid in explicit_readd}
    if not readd.issubset({row[0] for row in rows}):
        raise ValueError("readd must refer to an upsert")
    changed=0
    with _transaction(db,write=True):
        if _revision(db)!=expected_revision:
            raise RuntimeError("stale revision: recompute affected work")
        _require_clean(db)
        return _apply_rows(db,rows,removals,readd)

def _apply_rows(db,rows,removals,readd):
    changed=0
    for row in rows:
        hid,payload=row[:2]
        old=db.execute("SELECT payload FROM home_catalog_projection WHERE history_id=?",(hid,)).fetchone()
        if old and old[0]==payload:
            continue
        if old is None:
            last=db.execute("SELECT operation FROM home_catalog_changes WHERE history_id=? ORDER BY revision DESC LIMIT 1",(hid,)).fetchone()
            if last and last[0]=="delete" and hid not in readd:
                raise RuntimeError("deleted work requires explicit readd")
        rev=db.execute("INSERT INTO home_catalog_changes(history_id,operation,payload) VALUES (?,'upsert',?)",(hid,payload)).lastrowid
        db.execute("""INSERT INTO home_catalog_projection
            (history_id,payload,hidden,sort_at,viewed_at,added_at,title_key,original_title_key,revision)
            VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(history_id) DO UPDATE SET
            payload=excluded.payload,hidden=excluded.hidden,sort_at=excluded.sort_at,
            viewed_at=excluded.viewed_at,added_at=excluded.added_at,
            title_key=excluded.title_key,original_title_key=excluded.original_title_key,
            revision=excluded.revision""",(*row,rev))
        changed+=1
    for hid in removals:
        if db.execute("DELETE FROM home_catalog_projection WHERE history_id=?",(hid,)).rowcount:
            db.execute("INSERT INTO home_catalog_changes(history_id,operation,payload) VALUES (?,'delete',NULL)",(hid,))
            changed+=1
    return {"revision":_revision(db),"changed":changed}


def page(db, *, offset=0, limit=100, query="", revision=None):
    if not 0<=offset or not 1<=limit<=100 or (offset and revision is None):
        raise ValueError("invalid or unpinned page")
    query=str(query).strip().casefold()[:120]
    with _transaction(db):
        _require_clean(db)
        current=_revision(db)
        if revision is not None and revision!=current:
            return {"revision":current,"restart_required":True,"items":[]}
        total,hidden=db.execute("SELECT count(*),coalesce(sum(hidden),0) FROM home_catalog_projection").fetchone()
        where="WHERE instr(title_key,?)>0 OR instr(original_title_key,?)>0" if query else ""
        args=(query,query) if query else ()
        matching=db.execute("SELECT count(*) FROM home_catalog_projection "+where,args).fetchone()[0]
        rows=db.execute("SELECT payload FROM home_catalog_projection "+where+
            " ORDER BY sort_at DESC,viewed_at DESC,added_at DESC,title_key,history_id LIMIT ? OFFSET ?",(*args,limit,offset)).fetchall()
        return {"revision":current,"restart_required":False,"items":[json.loads(r[0]) for r in rows],
            "counts":{"total":total,"hidden":hidden,"visible":total-hidden},
            "matching":matching,"has_more":offset+len(rows)<matching}

def changes(db, *, after, until=None, limit=100):
    if not isinstance(after,int) or after<0 or not 1<=limit<=100:
        raise ValueError("invalid delta cursor")
    with _transaction(db):
        _require_clean(db)
        latest=_revision(db)
        upper=latest if until is None else until
        if not after<=upper<=latest:
            raise ValueError("invalid delta boundary")
        rows=db.execute("""SELECT revision,history_id,operation,payload FROM home_catalog_changes
            WHERE revision>? AND revision<=? ORDER BY revision LIMIT ?""",(after,upper,limit)).fetchall()
        return {"until":upper,"next":rows[-1][0] if rows else upper,
            "changes":[{"revision":r,"history_id":hid,"operation":op,"item":json.loads(payload) if payload else None} for r,hid,op,payload in rows],
            "has_more":bool(rows and rows[-1][0]<upper)}
