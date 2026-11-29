"""Exact catalog identity reconciliation; no title guesses or forced merges."""
import re
from collections import defaultdict, Counter

def _keys(meta):
    kind=str(meta.get("media_type") or "").lower()
    if kind not in {"movie","tv"}:
        return set()
    keys=set()
    tid=str(meta.get("tmdb_id") or "")
    if tid.isdigit() and int(tid)>0:
        keys.add(("tmdb",kind,str(int(tid))))
    iid=str(meta.get("imdb_id") or "").lower()
    if re.fullmatch(r"tt[0-9]+",iid):
        keys.add(("imdb",kind,iid))
    uid=str(meta.get("media_uid") or "")
    if uid:
        keys.add(("uid",kind,uid))
    return keys

def resolve(db, works):
    index=defaultdict(set)
    rows={}
    for uid,kind,tmdb,imdb in db.execute("SELECT media_uid,media_type,tmdb_id,imdb_id FROM media_items"):
        row={"media_uid":uid,"media_type":kind,"tmdb_id":tmdb,"imdb_id":imdb}
        rows[uid]=row
        for key in _keys(row):
            index[key].add(uid)
    for provider,ext,kind,uid in db.execute("SELECT provider,external_id,media_type,media_uid FROM media_aliases WHERE confirmed=1"):
        if uid in rows and provider in {"tmdb","imdb"} and kind==rows[uid]["media_type"]:
            index[(provider,kind,str(ext).lower())].add(uid)
    result={}
    for hid,metas in works.items():
        keys=set().union(*(_keys(m) for m in metas)) if metas else set()
        kinds={k[1] for k in keys}
        by_provider=defaultdict(set)
        for provider,kind,value in keys:
            by_provider[provider].add(value)
        evidence=[index[k] for k in keys if index.get(k)]
        candidates=set().union(*evidence) if evidence else set()
        if len(kinds)>1 or any(len(by_provider[p])>1 for p in ("tmdb","imdb")):
            result[hid]={"status":"conflicting_work_evidence","media_uid":None}
            continue
        if not candidates:
            result[hid]={"status":"unlinked","media_uid":None}
            continue
        # Intersect independent evidence; never choose one of several matches
        # solely by title, or discard a contradictory confirmed identifier.
        matches=set.intersection(*map(set,evidence))
        if len(matches)!=1:
            result[hid]={"status":"ambiguous_or_conflicting","media_uid":None}
            continue
        uid=next(iter(matches))
        row=rows[uid]
        row_keys=_keys(row)
        contradictory=any(by_provider[p] and v not in by_provider[p] for p,_,v in row_keys if p in ("tmdb","imdb"))
        if contradictory:
            result[hid]={"status":"conflicting_row_evidence","media_uid":None}
            continue
        result[hid]={"status":"linked","media_uid":uid}
    owners=Counter(x["media_uid"] for x in result.values() if x["status"]=="linked")
    for hid,x in result.items():
        if x["status"]=="linked" and owners[x["media_uid"]]>1:
            result[hid]={"status":"shared_uid_requires_review","media_uid":None}
    return result
