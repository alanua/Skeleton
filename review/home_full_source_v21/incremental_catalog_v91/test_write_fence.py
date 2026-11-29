from pathlib import Path
import sys,sqlite3,tempfile,json,copy
root=Path(sys.argv[1]);sys.path.insert(0,str(root))
import catalog_projection as p
import catalog_write_fence as w
with tempfile.TemporaryDirectory() as td:
 path=Path(td)/'test.sqlite3'
 db=sqlite3.connect(path)
 p.install(db);w.install_fence(db)
 a={'history_id':'a'*16,'title':'Fixture A','hidden':False}
 b={'history_id':'b'*16,'title':'Fixture B','hidden':False}
 rev=p.apply(db,upserts=[a,b],expected_revision=0)['revision']
 before=p.page(db)
 w.begin(db,operation_id='edit-1',affected_ids=[a['history_id']],expected_revision=rev)
 assert w.begin(db,operation_id='edit-1',affected_ids=[a['history_id']],expected_revision=rev)==w.pending(db)
 def rejected(fn):
  try:fn()
  except (RuntimeError,ValueError):return
  raise AssertionError('unsafe action accepted')
 rejected(lambda:p.page(db))
 rejected(lambda:p.changes(db,after=rev))
 rejected(lambda:p.apply(db,upserts=[b],expected_revision=rev))
 rejected(lambda:w.begin(db,operation_id='edit-2',affected_ids=[b['history_id']],expected_revision=rev))
 db.close()
 # Simulated crash after intent commit and before projection update.
 db=sqlite3.connect(path)
 assert w.pending(db)['operation_id']=='edit-1'
 rejected(lambda:p.page(db))
 rejected(lambda:w.finish(db,operation_id='edit-1',upserts=[b]))
 rejected(lambda:w.finish(db,operation_id='wrong',upserts=[a]))
 assert w.pending(db) is not None
 new=dict(a,hidden=True)
 r=w.finish(db,operation_id='edit-1',upserts=[new])
 assert r['changed']==1 and r['revision']==rev+1
 assert w.pending(db) is None
 items={i['history_id']:i for i in p.page(db)['items']}
 assert items=={a['history_id']:new,b['history_id']:b}
 d=p.changes(db,after=rev);assert len(d['changes'])==1 and d['changes'][0]['item']==new
 # A failed transaction must leave the intent and old data for recovery.
 w.begin(db,operation_id='delete-1',affected_ids=[b['history_id']],expected_revision=r['revision'])
 deleted=w.finish(db,operation_id='delete-1',deletes=[b['history_id']])
 assert deleted['changed']==1 and p.page(db)['counts']['total']==1
 w.begin(db,operation_id='stale-readd',affected_ids=[b['history_id']],expected_revision=deleted['revision'])
 rejected(lambda:w.finish(db,operation_id='stale-readd',upserts=[b]))
 assert w.pending(db)['operation_id']=='stale-readd'
 assert db.execute('SELECT count(*) FROM home_catalog_projection').fetchone()[0]==1
 assert w.finish(db,operation_id='stale-readd',deletes=[b['history_id']])['changed']==0
 assert p.page(db)['counts']['total']==1 and w.pending(db) is None
 assert db.execute('pragma quick_check').fetchone()[0]=='ok'
 print(json.dumps({'status':'PASS','crash_recovery':True,'exact_scope_guard':True,'read_fence':True,'single_card_delta':True,'stale_readd_blocked':True,'transaction_rollback_preserves_intent':True,'live_writes':0}))
