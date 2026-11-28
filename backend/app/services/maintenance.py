"""Explicit backup and opt-in retention; never deletes data without a verified backup."""
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone
from ..domain import now, uid


def backup(store, directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    name=f'backup-{uid()}.sqlite'
    path=directory/name
    with sqlite3.connect(store.path) as source, sqlite3.connect(path) as destination:
        source.backup(destination)
        if destination.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise RuntimeError('Backup integrity check failed')
    return {'id':name,'created':now(),'bytes':path.stat().st_size,'integrity':'ok'}


def retention_plan(store, tenant, days):
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    # Preserve any reviewed trace, regression input, or training benchmark.
    reviews={r['trace_id'] for r in store.rows('reviews',tenant)}
    tests={r['trace_id'] for r in store.rows('tests',tenant)}
    eligible=[r['trace']['trace_id'] for r in store.rows('traces',tenant)
              if r['created']<cutoff and r['trace']['trace_id'] not in reviews|tests]
    return {'cutoff':cutoff,'eligible_count':len(eligible),'trace_ids':eligible,'preserves_reviewed_traces':True}


def apply_retention(store,tenant,days,directory):
    plan=retention_plan(store,tenant,days)
    if not plan['trace_ids']:
        return {**plan,'deleted':0,'backup':None}
    snapshot=backup(store,directory)
    with store.db() as conn:
        count=0
        for trace_id in plan['trace_ids']:
            cursor=conn.execute('DELETE FROM traces WHERE tenant=? AND id=? AND NOT EXISTS (SELECT 1 FROM reviews WHERE tenant=? AND trace_id=?)', (tenant,trace_id,tenant,trace_id))
            count+=cursor.rowcount
    return {**plan,'deleted':count,'backup':snapshot}
