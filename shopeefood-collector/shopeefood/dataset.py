"""Local-only global dataset store; import CSV and committed checkpoint results."""
import argparse
import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from contextlib import closing
from .parser import RESTAURANT_FIELDS, REVIEW_FIELDS, as_id, mask_text, save_csv
from .checkpoint import atomic_json, run_lock, with_category


def stamp(value):
    if not value: return ''
    t = datetime.fromisoformat(str(value))
    if t.tzinfo is None: raise ValueError('collected_at must have a timezone')
    return t.astimezone(timezone.utc).isoformat(timespec='microseconds')


def normalized(row, fields):
    row = {k: row.get(k) for k in fields}
    row['restaurant_id'] = as_id(row['restaurant_id'])
    if fields == REVIEW_FIELDS:
        row['review_id'] = as_id(row['review_id'])
        row['review_text'] = mask_text(row['review_text'])
    else:
        if not isinstance(row['name'], str) or not row['name'].strip(): raise ValueError('Missing restaurant name')
        if isinstance(row['category_ids'], str) and row['category_ids']:
            row['category_ids'] = json.loads(row['category_ids'])
        if row['category_ids'] in ('', None): row['category_ids'] = []
        if not isinstance(row['category_ids'],list): raise ValueError('Invalid category_ids')
    return row


class DatasetManager:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=15)
        try:
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                self.db.execute('CREATE TABLE IF NOT EXISTS dataset_meta (version INTEGER NOT NULL)')
                version = self.db.execute('SELECT version FROM dataset_meta').fetchall()
                if not version: self.db.execute('INSERT INTO dataset_meta VALUES (1)')
                elif version != [(1,)]: raise ValueError('Unknown dataset version')
                self.db.execute('CREATE TABLE IF NOT EXISTS restaurants (restaurant_id TEXT PRIMARY KEY, collected_at_utc TEXT NOT NULL, payload TEXT NOT NULL)')
                self.db.execute('CREATE TABLE IF NOT EXISTS reviews (restaurant_id TEXT NOT NULL, review_id TEXT NOT NULL, collected_at_utc TEXT NOT NULL, has_text INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(restaurant_id,review_id))')
                self.db.execute('CREATE TABLE IF NOT EXISTS provenance (kind TEXT NOT NULL, restaurant_id TEXT NOT NULL, review_id TEXT NOT NULL, origin TEXT NOT NULL, source_file TEXT NOT NULL, collected_at_utc TEXT NOT NULL, PRIMARY KEY(kind,restaurant_id,review_id,origin,source_file,collected_at_utc))')
                self.db.execute('CREATE TABLE IF NOT EXISTS collection_context (origin TEXT NOT NULL, restaurant_id TEXT NOT NULL, location_id TEXT NOT NULL, category TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(origin,restaurant_id))')
                self.db.execute('CREATE INDEX IF NOT EXISTS review_text_count ON reviews(restaurant_id,has_text)')
        except BaseException:
            self.db.close(); raise

    def close(self): self.db.close()

    def _put(self, row, kind, origin):
        fields = RESTAURANT_FIELDS if kind == 'restaurant' else REVIEW_FIELDS
        row = normalized(row, fields)
        rid = row['restaurant_id']; review_id = row.get('review_id',''); ts = stamp(row['collected_at'])
        payload = json.dumps(row, ensure_ascii=False, allow_nan=False)
        if kind == 'restaurant':
            self.db.execute('INSERT INTO restaurants VALUES (?,?,?) ON CONFLICT(restaurant_id) DO UPDATE SET collected_at_utc=excluded.collected_at_utc,payload=excluded.payload WHERE excluded.collected_at_utc > restaurants.collected_at_utc', (rid,ts,payload))
        else:
            self.db.execute('INSERT INTO reviews VALUES (?,?,?,?,?) ON CONFLICT(restaurant_id,review_id) DO UPDATE SET collected_at_utc=excluded.collected_at_utc,has_text=excluded.has_text,payload=excluded.payload WHERE excluded.collected_at_utc > reviews.collected_at_utc', (rid,review_id,ts,int(bool((row['review_text'] or '').strip())),payload))
        if row['category']:
            table = 'restaurants' if kind == 'restaurant' else 'reviews'
            review_filter = ' AND review_id=?' if kind == 'review' else ''
            key = (rid, ts, review_id) if review_filter else (rid, ts)
            self.db.execute(
                f"""UPDATE {table} SET payload=json_set(payload, '$.category', ?)
                    WHERE restaurant_id=? AND collected_at_utc=?{review_filter}
                      AND COALESCE(json_extract(payload, '$.category'), '')=''""",
                (row['category'], *key),
            )
        self.db.execute('INSERT OR IGNORE INTO provenance VALUES (?,?,?,?,?,?)', (kind,rid,review_id,str(origin),str(row['source_file'] or ''),ts))

    def import_csv(self, restaurants, reviews):
        counts = Counter()
        # One transaction: malformed rows abort the entire import, not silently dropped.
        with self.db:
            for path,kind,fields in [(restaurants,'restaurant',RESTAURANT_FIELDS),(reviews,'review',REVIEW_FIELDS)]:
                path = Path(path).resolve()
                with path.open(encoding='utf-8-sig',newline='') as f:
                    reader = csv.DictReader(f)
                    required = {'restaurant_id','name'} if kind=='restaurant' else {'restaurant_id','review_id','review_text'}
                    if not required.issubset(reader.fieldnames or []): raise ValueError(f'Missing columns: {path.name}')
                    for row in reader:
                        try: self._put(row,kind,path)
                        except (ValueError,TypeError,KeyError) as exc: raise ValueError(f'{path.name}, CSV line {reader.line_num}: invalid row') from exc
                        counts[kind] += 1
        return dict(counts)

    def sync_checkpoint(self, run, restaurant_id=None):
        run = Path(run).resolve(); path = run/'checkpoint.sqlite3'
        if not path.is_file(): raise ValueError(f'Checkpoint not found: {run}')
        if path == self.path: raise ValueError('Global dataset cannot be a checkpoint')
        count = 0
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as cp:
            if cp.execute("SELECT value FROM meta WHERE key='version'").fetchone()!=('1',): raise ValueError('Unsupported checkpoint version')
            query = "SELECT restaurant_id,restaurant,reviews,report FROM results WHERE state='COMPLETED'"
            params = ()
            if restaurant_id is not None: query += ' AND restaurant_id=?'; params = (as_id(restaurant_id),)
            cfg=json.loads(cp.execute("SELECT value FROM meta WHERE key='config'").fetchone()[0])
            category = cfg.get('category')
            with self.db:
                for rid,store,rows,report in cp.execute(query,params):
                    rid=as_id(rid); store=json.loads(store); rows=json.loads(rows)
                    if as_id(store['restaurant_id'])!=rid or not isinstance(rows,list) or any(as_id(r['restaurant_id'])!=rid for r in rows): raise ValueError('Checkpoint restaurant mismatch')
                    self._put(with_category(store, category),'restaurant',run)
                    for row in rows: self._put(with_category(row, category),'review',run)
                    if cfg.get('anchor'):
                        evidence=json.loads(report).get('location_evidence')
                        if not isinstance(evidence,dict) or evidence.get('location_id')!=cfg['anchor']['id']:
                            raise ValueError('Missing verified location evidence in checkpoint')
                        self.db.execute('INSERT OR IGNORE INTO collection_context VALUES (?,?,?,?,?)',(str(run),rid,cfg['anchor']['id'],cfg['category'],json.dumps(evidence,ensure_ascii=False,allow_nan=False)))
                    count += 1
        return count

    def count_reviews(self, rid):
        return self.db.execute('SELECT COUNT(*) FROM reviews WHERE restaurant_id=? AND has_text=1 AND EXISTS (SELECT 1 FROM restaurants WHERE restaurant_id=?)',(rid,rid)).fetchone()[0]

    def export(self, out):
        out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
        # Serialize exports and read all three datasets from one SQLite snapshot.
        with run_lock(out):
            self.db.execute('BEGIN')
            try:
                restaurant_count = self.db.execute('SELECT COUNT(*) FROM restaurants').fetchone()[0]
                orphan_count = self.db.execute('SELECT COUNT(*) FROM reviews v WHERE NOT EXISTS (SELECT 1 FROM restaurants r WHERE r.restaurant_id=v.restaurant_id)').fetchone()[0]
                review_count,empty = self.db.execute('SELECT COUNT(*),COALESCE(SUM(1-has_text),0) FROM reviews').fetchone()
                sources=self.db.execute('SELECT COUNT(DISTINCT origin) FROM provenance').fetchone()[0]
                def rows(sql): return (json.loads(r[0]) for r in self.db.execute(sql))
                save_csv(out/'restaurants.csv',rows('SELECT payload FROM restaurants ORDER BY restaurant_id'),RESTAURANT_FIELDS)
                save_csv(out/'reviews.csv',rows('SELECT v.payload FROM reviews v JOIN restaurants r USING(restaurant_id) ORDER BY v.restaurant_id,v.review_id'),REVIEW_FIELDS)
                save_csv(out/'orphan_reviews.csv',rows('SELECT v.payload FROM reviews v WHERE NOT EXISTS (SELECT 1 FROM restaurants r WHERE r.restaurant_id=v.restaurant_id) ORDER BY v.restaurant_id,v.review_id'),REVIEW_FIELDS)
                save_csv(out/'collection_context.csv', ({'origin':origin,'restaurant_id':rid,'location_id':lid,'category':cat,**json.loads(evidence)} for origin,rid,lid,cat,evidence in self.db.execute('SELECT * FROM collection_context ORDER BY origin,restaurant_id')), ['origin','restaurant_id','location_id','category','anchor_latitude','anchor_longitude','observed_latitude','observed_longitude','distance_m'])
                stats={'unique_restaurants':restaurant_count,'unique_reviews':review_count,'exported_reviews':review_count-orphan_count,'orphan_reviews':orphan_count,'empty_review_text_all':empty,'sources':sources}
                atomic_json(out/'stats.json',stats)
            finally: self.db.rollback()
        print('[GLOBAL_EXPORT]',json.dumps(stats,ensure_ascii=False),flush=True)
        return stats


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=Path('data/dataset.sqlite3'))
    p.add_argument('--out',type=Path,default=Path('data/global_processed'))
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('import-csv'); a.add_argument('--restaurants',required=True,type=Path); a.add_argument('--reviews',required=True,type=Path)
    a=sub.add_parser('sync-run'); a.add_argument('run',type=Path)
    a=sub.add_parser('sync-all'); a.add_argument('root',type=Path)
    sub.add_parser('export')
    a=sub.add_parser('count'); a.add_argument('restaurant_id')
    args=p.parse_args()
    if args.command=='import-csv':
        targets={(args.out/name).resolve() for name in ('restaurants.csv','reviews.csv','orphan_reviews.csv')}
        if targets.intersection({args.restaurants.resolve(),args.reviews.resolve()}): p.error('Export directory must not overwrite input CSVs')
    if args.db.name.lower()=='checkpoint.sqlite3': p.error('Global database must not be a checkpoint')
    dm=DatasetManager(args.db)
    try:
        if args.command=='import-csv': print('[IMPORT]',dm.import_csv(args.restaurants,args.reviews))
        elif args.command=='sync-run': print('[SYNC]',dm.sync_checkpoint(args.run))
        elif args.command=='sync-all':
            for path in sorted(args.root.rglob('checkpoint.sqlite3')): print('[SYNC]',path.parent,dm.sync_checkpoint(path.parent))
        elif args.command=='count': print(dm.count_reviews(as_id(args.restaurant_id))); return
        dm.export(args.out)
    finally: dm.close()

if __name__=='__main__': main()
