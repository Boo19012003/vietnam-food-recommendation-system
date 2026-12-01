"""Single-category collection workflow and command line."""
import argparse
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from .android import Controller, NavigationError, RecoverableNavigationError, boot, screen
from .capture import Capture, CaptureTimeout, TemporaryServerError, wait_pair
from .config import load_config
from .dataset import DatasetManager
from .checkpoint import Checkpoint, run_lock, atomic_json, detail_row, review_rows, classify
from .review_pagination import DEFAULT_MAX_REVIEWS, DEFAULT_MAX_SWIPES, MIN_REVIEWS, collect_reviews
from .restaurant_pagination import (
    CATEGORY_LABELS, DEFAULT_LIST_IDLE_LIMIT, DEFAULT_MAX_LIST_SWIPES,
    DEFAULT_RESTAURANTS, MAX_RESTAURANTS, RestaurantNavigator,
)


def run(args, output, cp=None, dataset=None):
    navigator=RestaurantNavigator(max_list_swipes=args.max_list_swipes,idle_limit=args.list_idle_limit)
    qualified=cp.completed_count() if cp else 0
    global_skips = 0
    if cp:
        navigator.seen_ids.update(cp.known_ids())
        if qualified>=args.restaurants:
            print('[RESUME] Target already reached; no app launch',flush=True); cp.export(); return
        if cp.config.get('anchor'):
            raise ValueError('Automatic location switching was removed; start a new run at the current app location')
    import uiautomator2 as u2
    attempt=cp.begin() if cp else None
    event_dir=output/'attempts'/f'{attempt:04d}'/'events' if cp else output/'events'
    capture=None; server=None; report=[]; state='INTERRUPTED'; reason='unexpected_stop'
    try:
        capture=Capture(event_dir)
        print('[RUN]',output,flush=True)
        if cp: print(f'[RESUME] completed={qualified}/{args.restaurants} attempt={attempt} known_ids={len(navigator.seen_ids)}',flush=True)
        if not args.ui_only:
            server=capture.serve()
            if args.toolkit_exe: subprocess.Popen([args.toolkit_exe])
        boot(args.serial,args.avd)
        d=u2.connect(args.serial); c=Controller(d,None if args.ui_only else capture)
        d.screen_on()
        if not args.ui_only:
            end=time.monotonic()+30
            while time.monotonic()<end:
                if any('Interception active' in n.get('content-desc','') for n in c.root().iter('node')): break
                time.sleep(1)
            else: raise RuntimeError('Interception active not verified; connect HTTP Toolkit once')
        c.start_category(args.category)

        while qualified<args.restaurants:
            candidate = navigator.next_candidate(c, None if args.ui_only else capture)
            if candidate is None: break
            name=candidate.name; rid=None
            if cp: cp.current(attempt,name)
            print('[OPEN]',name,flush=True)
            r, detail_mark = c.open_restaurant(name)
            if cp:
                detail=wait_pair(capture,'detail',detail_mark)
                store=detail_row(capture.check(0),detail,attempt,detail_mark)
                rid=store['restaurant_id']; cp.current(attempt,name,rid)
                if not navigator.register_id(rid):
                    print('[SKIP] Known restaurant ID',rid,flush=True)
                    cp.current(attempt); c.return_to_category(args.category); continue
                if dataset is not None:
                    available=dataset.count_reviews(rid)
                    if available>=args.max_reviews:
                        global_skips+=1
                        print(f'[GLOBAL_SKIP] {rid} nonempty_reviews={available}',flush=True)
                        cp.current(attempt); c.return_to_category(args.category); continue
            if screen(r)=='DETAIL':
                m=capture.mark(); c.click_text(r,'Đánh giá'); r=c.wait({'REVIEW_TOP'})
                if cp: wait_pair(capture,'reviews',m,rid)
            m=capture.mark(); c.click_text(r,'Kèm bình luận')
            if cp:
                result=collect_reviews(c,capture,rid,m,max_reviews=args.max_reviews,max_swipes=args.max_swipes,idle_limit=args.idle_limit)
                snapshot,rows=review_rows(capture.check(0),rid,m,attempt,args.max_reviews)
                result={**result,**snapshot,'saved_reviews':len(rows)}
                status=classify(result,len(rows),cp.config['min_reviews'])
                info={'name':name,'restaurant_id':rid,'status':status,**result}
                print('[REVIEW_RESULT]',info,flush=True)
                if status=='PARTIAL':
                    # Preserve sanitized event files, but do not commit incomplete data.
                    atomic_json(event_dir.parent/'partial.json',info)
                    reason=result['stop_reason']; state='PARTIAL'
                    print('[PARTIAL] Resume manually after checking the cause',flush=True)
                    break
                cp.commit(attempt,status,info,store if status=='COMPLETED' else None,rows if status=='COMPLETED' else [])
                qualified=cp.completed_count()
                if dataset is not None and status=='COMPLETED':
                    dataset.sync_checkpoint(output,rid)
            else:
                for i in range(args.swipes):
                    c.wait({'REVIEW_TOP','DETAIL_OR_SCROLLED'}); print(f'[SCROLL] {i+1}/{args.swipes}',flush=True); c.scroll()
                qualified+=1
                report.append({'name':name,'status':'pilot_finished','swipes':args.swipes})
                atomic_json(output/'report.json',report)
            if qualified<args.restaurants: c.return_to_category(args.category)
        if state!='PARTIAL':
            reason='target_reached' if qualified>=args.restaurants else navigator.stop_reason or 'discovery_stopped'
            state='COMPLETED' if reason=='target_reached' else 'PAUSED'
        capture.check(0)
        print('[DISCOVERY_SUMMARY]',{**navigator.summary(),'qualified':qualified,'requested':args.restaurants,'global_skips':global_skips,'stop_reason':reason},flush=True)
    except (Exception,KeyboardInterrupt) as e:
        state='INTERRUPTED'; reason=type(e).__name__
        print('[STOP]',str(e) or reason,flush=True)
        frame = traceback.extract_tb(e.__traceback__)[-1]
        retryable = isinstance(e, (RecoverableNavigationError, CaptureTimeout, TemporaryServerError,
                                   ConnectionError, TimeoutError, subprocess.TimeoutExpired))
        message = str(e)
        known_message = isinstance(e, (NavigationError, CaptureTimeout, TemporaryServerError)) or message.startswith((
            'Category list viewport', 'Category tabs not recognized', 'Missing or ambiguous UI label',
            'Access/auth/rate limit', 'Interception active not verified',
        ))
        atomic_json((event_dir.parent if cp else output)/'stop.json', {
            'type': reason, 'retryable': retryable,
            'source': f'{Path(frame.filename).name}:{frame.lineno}',
            'message': message if known_message else reason,
        })
        raise
    finally:
        try:
            if server: server.shutdown(); server.server_close()
        finally:
            if cp:
                cp.finish(attempt,state,reason)
                cp.export()


def main():
    p=argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument('--config',type=Path)
    p.add_argument('--output-dir',default='data')
    p.add_argument('--dataset-db')
    p.add_argument('--dataset-export-dir')
    p.add_argument('--max-reviews',type=int,default=DEFAULT_MAX_REVIEWS)
    p.add_argument('--max-swipes',type=int,default=DEFAULT_MAX_SWIPES)
    p.add_argument('--idle-limit',type=int,default=3)
    p.add_argument('--restaurants',type=int,default=DEFAULT_RESTAURANTS,choices=range(1,MAX_RESTAURANTS+1))
    p.add_argument('--max-list-swipes',type=int,default=DEFAULT_MAX_LIST_SWIPES)
    p.add_argument('--list-idle-limit',type=int,default=DEFAULT_LIST_IDLE_LIMIT)
    p.add_argument('--avd'); p.add_argument('--serial',default='emulator-5554'); p.add_argument('--toolkit-exe')
    p.add_argument('--category',default='Trà Sữa'); p.add_argument('--swipes',type=int,default=3,choices=range(0,11))
    p.add_argument('--ui-only',action='store_true'); p.add_argument('--resume',type=Path)
    args=p.parse_args()
    if args.config and args.resume: p.error('--resume uses saved config; do not pass --config')
    if args.config:
        try: p.set_defaults(**load_config(args.config))
        except ValueError as e: p.error(str(e))
        args=p.parse_args()
    if args.ui_only and args.resume: p.error('--resume is for data collection, not --ui-only')
    def explicit(field):
        option='--'+field.replace('_','-')
        return any(x==option or x.startswith(option+'=') for x in sys.argv[1:])
    fields=('avd','serial','category','restaurants','max_reviews','max_swipes','idle_limit','max_list_swipes','list_idle_limit')
    storage_fields=('dataset_db','dataset_export_dir')
    for field in storage_fields:
        val=getattr(args,field)
        if val: setattr(args,field,str(Path(val).resolve()))
    output=args.resume if args.resume else Path(args.output_dir)/datetime.now().strftime('run_%Y%m%d_%H%M%S_%f')
    if args.resume and not (output/'checkpoint.sqlite3').is_file(): p.error('No checkpoint.sqlite3 in resume directory')
    if not args.resume: output.mkdir(parents=True,exist_ok=False)
    with run_lock(output):
        cp=None; dataset=None
        try:
            if args.resume:
                cp=Checkpoint(output)
                for field in fields:
                    saved=cp.config[field]
                    if explicit(field) and getattr(args,field)!=saved: p.error(f'--{field.replace("_","-")} differs from checkpoint; start a new run')
                    setattr(args,field,saved)
                if cp.config['min_reviews']!=MIN_REVIEWS: p.error('MIN_REVIEWS differs from checkpoint')
                # Old checkpoints can still be resumed, but use the standalone sync command to merge them.
                for field in storage_fields:
                    saved=cp.config.get(field)
                    if explicit(field) and getattr(args,field)!=saved: p.error('Storage differs from checkpoint; use python -m shopeefood.dataset sync-run')
                    setattr(args,field,saved)
                if not explicit('toolkit_exe'): args.toolkit_exe=cp.config.get('toolkit_exe')
            if not 1<=args.restaurants<=MAX_RESTAURANTS: p.error('Invalid restaurant limit')
            if min(args.max_swipes,args.idle_limit,args.max_list_swipes,args.list_idle_limit,args.max_reviews)<=0: p.error('Limits must be positive')
            if not args.ui_only and args.max_reviews<MIN_REVIEWS: p.error(f'--max-reviews must be >= {MIN_REVIEWS}')
            if args.dataset_export_dir and not args.dataset_db: p.error('dataset export requires dataset database')
            if args.dataset_db and not args.dataset_export_dir: args.dataset_export_dir=str(Path(args.dataset_db).parent/'global_processed')
            if args.dataset_db and Path(args.dataset_db).name.lower()=='checkpoint.sqlite3': p.error('Global database must not be named checkpoint.sqlite3')
            if args.dataset_export_dir and Path(args.dataset_export_dir).resolve()==(output/'processed').resolve(): p.error('Global export must be separate from per-run export')
            if not args.ui_only and cp is None:
                cp=Checkpoint(output,{**{f:getattr(args,f) for f in fields+storage_fields+('toolkit_exe',)},'min_reviews':MIN_REVIEWS})
            if cp and args.dataset_db:
                dataset=DatasetManager(args.dataset_db)
                print('[GLOBAL_SYNC] recovered',dataset.sync_checkpoint(output),'restaurants',flush=True)
            try:
                run(args,output,cp,dataset)
            finally:
                if dataset is not None:
                    # Checkpoint is authoritative; repeat sync repairs a stop between the two commits.
                    previous_error = sys.exc_info()[0] is not None
                    try:
                        dataset.sync_checkpoint(output)
                        dataset.export(args.dataset_export_dir)
                    except Exception as sync_error:
                        print('[GLOBAL_SYNC_ERROR]', str(sync_error), flush=True)
                        if not previous_error: raise
        finally:
            if dataset: dataset.close()
            if cp: cp.close()

if __name__=='__main__': main()
