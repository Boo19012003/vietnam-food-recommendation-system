"""Durable per-restaurant checkpoint for authorized local collection only."""
import json
import os
import sqlite3
import hashlib
import re
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from .parser import as_id, save_csv, RESTAURANT_FIELDS, REVIEW_FIELDS
from .review_pagination import progress, MIN_REVIEWS


def with_category(row, category):
    if isinstance(category, str) and category.strip():
        return {**row, 'category': category}
    return row


def now():
    return datetime.now(timezone.utc).isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def atomic_json(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        f.write(dump(value)); f.flush(); os.fsync(f.fileno())
    tmp.replace(path)


@contextmanager
def run_lock(folder):
    """OS lock released on process exit, including abnormal termination."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / '.collector.lock').open('a+b') as f:
        f.seek(0, 2)
        if f.tell() == 0:
            f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            try: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as e: raise RuntimeError('Run already locked by another process') from e
        else:
            import fcntl
            try: fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as e: raise RuntimeError('Run already locked by another process') from e
        try: yield
        finally:
            f.seek(0)
            if os.name == 'nt': msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class Checkpoint:
    def __init__(self, folder, config=None):
        self.folder = Path(folder)
        self.path = self.folder / 'checkpoint.sqlite3'
        if config is None and not self.path.is_file():
            raise ValueError('No checkpoint.sqlite3; old runs cannot be resumed automatically')
        if config is not None and self.path.exists():
            raise ValueError('Checkpoint exists; use --resume')
        self.db = sqlite3.connect(self.path)
        try:
            self.db.execute('PRAGMA synchronous=FULL')
            if config is not None:
                with self.db:
                    self.db.execute('CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
                    self.db.execute('CREATE TABLE attempts (id INTEGER PRIMARY KEY, started_at TEXT, ended_at TEXT, state TEXT, reason TEXT, name TEXT, restaurant_id TEXT)')
                    self.db.execute('CREATE TABLE results (restaurant_id TEXT PRIMARY KEY, state TEXT NOT NULL, report TEXT NOT NULL, restaurant TEXT, reviews TEXT NOT NULL, attempt_id INTEGER NOT NULL)')
                    self.db.executemany('INSERT INTO meta VALUES (?,?)', [('version','1'),('config',dump(config))])
            if self.db.execute("SELECT value FROM meta WHERE key='version'").fetchone() != ('1',):
                raise ValueError('Unsupported checkpoint version')
            self.config = json.loads(self.db.execute("SELECT value FROM meta WHERE key='config'").fetchone()[0])
        except BaseException:
            self.db.close(); raise

    def close(self): self.db.close()

    def begin(self):
        with self.db:
            self.db.execute("UPDATE attempts SET state='INTERRUPTED', ended_at=?, reason='previous_process_ended' WHERE state='IN_PROGRESS'", (now(),))
            cur = self.db.execute("INSERT INTO attempts(started_at,state) VALUES (?,'IN_PROGRESS')", (now(),))
            aid = cur.lastrowid
        return aid

    def current(self, attempt, name=None, rid=None):
        with self.db:
            self.db.execute('UPDATE attempts SET name=?,restaurant_id=? WHERE id=?', (name,rid,attempt))

    def finish(self, attempt, state, reason):
        with self.db:
            self.db.execute('UPDATE attempts SET state=?,reason=?,ended_at=? WHERE id=?', (state,reason,now(),attempt))

    def known_ids(self):
        return {r[0] for r in self.db.execute('SELECT restaurant_id FROM results')}

    def completed_count(self):
        return self.db.execute("SELECT COUNT(*) FROM results WHERE state='COMPLETED'").fetchone()[0]

    def commit(self, attempt, state, report, restaurant=None, reviews=()):
        rid = as_id(report['restaurant_id'])
        if state not in ('COMPLETED','SKIPPED'): raise ValueError('Not a terminal restaurant state')
        reviews = list(reviews)
        if state == 'COMPLETED':
            if not restaurant or as_id(restaurant['restaurant_id']) != rid: raise ValueError('Restaurant mismatch')
            if any(as_id(r['restaurant_id']) != rid for r in reviews): raise ValueError('Review merchant mismatch')
            count = len({as_id(r['review_id']) for r in reviews})
            if count != len(reviews) or not self.config['min_reviews'] <= count <= self.config['max_reviews']:
                raise ValueError('Invalid committed review count')
            category = self.config.get('category')
            restaurant = with_category(restaurant, category)
            reviews = [with_category(row, category) for row in reviews]
        elif restaurant is not None or reviews:
            raise ValueError('Skipped rows must not enter final dataset')
        with self.db:
            self.db.execute('INSERT INTO results VALUES (?,?,?,?,?,?)', (rid,state,dump(report),dump(restaurant) if restaurant else None,dump(reviews),attempt))
            self.db.execute('UPDATE attempts SET name=NULL,restaurant_id=NULL WHERE id=?', (attempt,))
        print('[CHECKPOINT]', rid, state, f'completed={self.completed_count()}/{self.config["restaurants"]}', flush=True)

    def export(self):
        restaurants, reviews, report = [], [], []
        category = self.config.get('category')
        for state, info, store, rows in self.db.execute('SELECT state,report,restaurant,reviews FROM results ORDER BY restaurant_id'):
            report.append(json.loads(info))
            if state == 'COMPLETED':
                restaurants.append(with_category(json.loads(store), category))
                reviews.extend(with_category(row, category) for row in json.loads(rows))
        out = self.folder/'processed'; out.mkdir(exist_ok=True)
        save_csv(out/'restaurants.csv',restaurants,RESTAURANT_FIELDS)
        save_csv(out/'reviews.csv',reviews,REVIEW_FIELDS)
        stats={'unique_restaurants':len(restaurants),'unique_reviews':len(reviews),'skipped_restaurants':len(report)-len(restaurants),'reviews_with_empty_text':sum(not (r.get('review_text') or '').strip() for r in reviews),'reviews_without_source_page':sum(r.get('source_page') is None for r in reviews)}
        atomic_json(out/'stats.json',stats); atomic_json(self.folder/'report.json',report)
        print('[EXPORT]',dump(stats),flush=True)
        return stats


def source_file(attempt, event):
    token = hashlib.sha256(event['id'].encode()).hexdigest()[:24]
    return f'attempts/{attempt:04d}/events/{event["kind"]}_{token}_{event["event"]}.json'


def detail_row(events, detail, attempt, mark):
    rid = as_id(detail['body']['restaurant_id'])
    request = next((e for e in events[mark:] if e['kind']=='detail' and e['event']=='request' and e['id']==detail['id']),None)
    if request is None or not re.fullmatch(r'/api/v1/sdp/'+re.escape(rid)+r'/detail',request.get('path','')) or detail.get('status')!=200 or detail.get('body_state')!='projected':
        raise RuntimeError('Detail request/response mismatch; stop')
    return {**detail['body'],'collected_at':request.get('received_at'),'source_file':source_file(attempt,detail)}


def review_rows(events, rid, mark, attempt, cap):
    """Use only matched, validated post-filter pairs in the current attempt."""
    rid=as_id(rid)
    snapshot=progress(events,rid,mark)  # existing validation of status/page/merchant
    requests={e['id']:e for e in events[mark:] if e['kind']=='reviews' and e['event']=='request' and str((e.get('body') or {}).get('merchant_id'))==rid}
    rows={}
    for e in events[mark:]:
        if e['kind']!='reviews' or e['event']!='response' or e['id'] not in requests: continue
        req=requests[e['id']]; page=int(req['body']['page_num'])
        for r in e['body']['reviews']:
            review_id=as_id(r['review_id'])
            if review_id not in rows and len(rows)>=cap: continue
            rows[review_id]={**r,'restaurant_id':rid,'review_id':review_id,'collected_at':req.get('received_at'),'source_file':source_file(attempt,e),'source_page':page}
    return snapshot,list(rows.values())


def classify(result, actual, minimum=MIN_REVIEWS):
    reason=result['stop_reason']
    if reason=='below_minimum_reviews': return 'SKIPPED' if actual<minimum else 'PARTIAL'
    if reason in ('target_reached','api_has_no_more'):
        if actual>=minimum: return 'COMPLETED'
        if reason=='api_has_no_more':
            # Page numbers may be non-contiguous in the observed UI. Require an
            # explicit end-of-data signal and no outstanding next page instead.
            if result.get('has_more') is False and result.get('pending_next_page') is False:
                return 'SKIPPED'
        return 'PARTIAL'
    return 'PARTIAL'


def main():
    import argparse
    p=argparse.ArgumentParser(description='Rebuild CSVs from committed local checkpoint (no network)')
    p.add_argument('run',type=Path); args=p.parse_args()
    if not (args.run/'checkpoint.sqlite3').is_file(): p.error('checkpoint not found')
    with run_lock(args.run):
        cp=Checkpoint(args.run)
        try: cp.export()
        finally: cp.close()


if __name__ == '__main__':
    main()
