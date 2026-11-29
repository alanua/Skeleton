"""Review-only write fence for the incremental catalog projection.

The existing JSON writers remain authoritative until migration is approved.
An intent MUST be committed before touching legacy inputs. Until its
verified affected-work projection is committed, delta and page reads fail
closed. Recovery replays/reconciles the recorded scope, never guesses it.
"""
import json
import re
from catalog_projection import _transaction, _revision, _id, _apply_rows, _row

def install_fence(db):
    with _transaction(db,write=True):
        db.execute("""CREATE TABLE IF NOT EXISTS home_catalog_write_intent (
            slot INTEGER PRIMARY KEY CHECK(slot=1), operation_id TEXT NOT NULL,
            expected_revision INTEGER NOT NULL, affected_ids TEXT NOT NULL)""")

def pending(db):
    row=db.execute("SELECT operation_id,expected_revision,affected_ids FROM home_catalog_write_intent WHERE slot=1").fetchone()
    if row is None:
        return None
    return {"operation_id":row[0],"expected_revision":row[1],"affected_ids":json.loads(row[2])}

def begin(db, *, operation_id, affected_ids, expected_revision):
    if not isinstance(operation_id,str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}",operation_id):
        raise ValueError("invalid operation identity")
    ids=sorted({_id(hid) for hid in affected_ids})
    if not ids:
        raise ValueError("unknown affected scope; reconcile before update")
    intent={"operation_id":operation_id,"expected_revision":expected_revision,"affected_ids":ids}
    with _transaction(db,write=True):
        existing=pending(db)
        if existing==intent:
            return existing
        if existing is not None:
            raise RuntimeError("another catalog mutation requires reconciliation")
        if _revision(db)!=expected_revision:
            raise RuntimeError("stale revision")
        db.execute("INSERT INTO home_catalog_write_intent VALUES (1,?,?,?)",
                   (operation_id,expected_revision,json.dumps(ids)))
        return intent

def finish(db, *, operation_id, upserts=(), deletes=(), explicit_readd=()):
    rows=[_row(item) for item in upserts]
    removals=[_id(hid) for hid in deletes]
    ids=[row[0] for row in rows]+removals
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate identity in change batch")
    readd={_id(hid) for hid in explicit_readd}
    if not readd.issubset({row[0] for row in rows}):
        raise ValueError("readd must refer to an upsert")
    with _transaction(db,write=True):
        intent=pending(db)
        if intent is None or intent["operation_id"]!=operation_id:
            raise RuntimeError("missing or mismatched write intent")
        if sorted(ids)!=intent["affected_ids"]:
            raise RuntimeError("projection does not cover exact affected scope")
        if _revision(db)!=intent["expected_revision"]:
            raise RuntimeError("revision changed while intent was pending")
        result=_apply_rows(db,rows,removals,readd)
        db.execute("DELETE FROM home_catalog_write_intent WHERE slot=1")
        return result
