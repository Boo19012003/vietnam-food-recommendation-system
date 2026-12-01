"""Sequential category batches for authorized UI collection; no direct network calls."""
import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .checkpoint import Checkpoint, atomic_json, run_lock, now
from .config import load_batch_config
from .restaurant_pagination import (DEFAULT_RESTAURANTS, MAX_RESTAURANTS,
                                  DEFAULT_MAX_LIST_SWIPES, DEFAULT_LIST_IDLE_LIMIT)
from .review_pagination import DEFAULT_MAX_REVIEWS, DEFAULT_MAX_SWIPES, MIN_REVIEWS

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULTS = dict(avd=None, serial='emulator-5554', toolkit_exe=None,
                restaurants=DEFAULT_RESTAURANTS, max_reviews=DEFAULT_MAX_REVIEWS,
                max_swipes=DEFAULT_MAX_SWIPES, idle_limit=3,
                max_list_swipes=DEFAULT_MAX_LIST_SWIPES,
                list_idle_limit=DEFAULT_LIST_IDLE_LIMIT)
MAX_RECOVERY_ATTEMPTS = 3


def make_plan(path, restaurants=None, max_reviews=None, categories=None):
    options = load_batch_config(path)
    root = Path(options.pop('output_dir', Path(path).resolve().parent/'data')).resolve()
    labels = options.pop('categories')
    if categories is not None:
        if len(set(categories)) != len(categories) or any(x not in labels for x in categories):
            raise ValueError('--category must select distinct exact labels from config')
        labels = categories
    cfg = {**DEFAULTS, **options, 'min_reviews': MIN_REVIEWS}
    if restaurants is not None: cfg['restaurants'] = restaurants
    if max_reviews is not None: cfg['max_reviews'] = max_reviews
    if not 1 <= cfg['restaurants'] <= MAX_RESTAURANTS:
        raise ValueError(f'restaurants must be 1..{MAX_RESTAURANTS}')
    if cfg['max_reviews'] < MIN_REVIEWS: raise ValueError(f'max_reviews must be >= {MIN_REVIEWS}')
    if min(cfg[k] for k in ('max_swipes','idle_limit','max_list_swipes','list_idle_limit')) <= 0:
        raise ValueError('Pagination limits must be positive')
    # A batch always shares one global DB. No silent independent datasets.
    cfg['dataset_db'] = str(Path(cfg.get('dataset_db') or root/'dataset.sqlite3').resolve())
    cfg['dataset_export_dir'] = str(Path(cfg.get('dataset_export_dir') or root/'global_processed').resolve())
    if Path(cfg['dataset_db']).name.lower() == 'checkpoint.sqlite3':
        raise ValueError('Global database cannot be a checkpoint')
    return root, {'version': 1, 'created_at': now(), 'tasks': [
        {'id': f'{i:03d}', 'config': {**cfg, 'category': label}}
        for i,label in enumerate(labels,1)]}


def read_plan(folder):
    plan = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if plan.get('version') != 1 or not isinstance(plan.get('tasks'), list) or not plan['tasks']:
        raise ValueError('Invalid batch manifest')
    for i,task in enumerate(plan['tasks'],1):
        if task['id'] != f'{i:03d}' or not isinstance(task['config'],dict):
            raise ValueError('Invalid task manifest')
    return plan


def task_dir(folder,task):
    return folder/'tasks'/task['id']


def inspect_task(folder,task):
    run = task_dir(folder,task)
    target = task['config']['restaurants']
    result = {'task_id':task['id'], 'category':task['config']['category'],
              'run_dir':str(run), 'target':target, 'completed':0, 'state':'PENDING', 'reason':None}
    if task['config'].get('anchor'):
        result['location_id'] = task['config']['anchor']['id']
        result['location_name'] = task['config']['anchor']['name']
    if not (run/'checkpoint.sqlite3').exists():
        if (run/'task_done.json').exists(): raise ValueError('Completion marker without checkpoint')
        return result
    cp = Checkpoint(run)
    try:
        if cp.config != task['config']: raise ValueError('Checkpoint config differs from batch manifest')
        result['completed'] = cp.completed_count()
        last = cp.db.execute('SELECT state,reason,id FROM attempts ORDER BY id DESC LIMIT 1').fetchone()
        if last:
            result['state'], result['reason'], result['attempt_id'] = last
            if last[0]=='IN_PROGRESS': result['state']='INTERRUPTED_OR_RUNNING'
    finally: cp.close()
    if (run/'task_done.json').exists():
        if result['completed'] < target: raise ValueError('Invalid completion marker')
        result['state']='COMPLETED'; result['reason']='target_reached_and_synced'
    elif result['completed'] >= target:
        result['state']='SYNC_PENDING'; result['reason']='target_committed_but_batch_not_confirmed'
    return result


def snapshot(folder,plan):
    tasks = [inspect_task(folder,t) for t in plan['tasks']]
    return {'tasks':tasks, 'completed_tasks':sum(t['state']=='COMPLETED' for t in tasks),
            'total_tasks':len(tasks), 'completed_restaurants':sum(t['completed'] for t in tasks),
            'target_restaurants':sum(t['target'] for t in tasks)}


def publish(folder,plan):
    value=snapshot(folder,plan)
    atomic_json(folder/'status.json',value)
    print('[BATCH_STATUS]',json.dumps(value,ensure_ascii=False),flush=True)
    return value


def collect_task(folder, plan, task, command, info, runner, auto_recover):
    run = task_dir(folder, task)
    for retries in range(MAX_RECOVERY_ATTEMPTS + 1):
        previous_attempt = info.get('attempt_id')
        try:
            child = runner(command, check=False, cwd=PROJECT_DIR)
        except BaseException:
            publish(folder, plan)
            raise
        info = inspect_task(folder, task)
        success = child.returncode == 0 and info['completed'] >= info['target']
        if not auto_recover or (success and retries == 0):
            return child, info

        attempt = info.get('attempt_id')
        failure = {'type': info['reason']}
        if attempt is not None and attempt != previous_attempt:
            stop = run / 'attempts' / f'{attempt:04d}' / 'stop.json'
            if stop.is_file():
                failure = json.loads(stop.read_text(encoding='utf-8'))
            elif info['state'] == 'PARTIAL' and info['reason'] == 'review_loading_timeout':
                partial = stop.with_name('partial.json')
                stage = json.loads(partial.read_text(encoding='utf-8')).get('wait_stage') if partial.is_file() else None
                failure = {'type': info['reason'], 'retryable': stage != 'unrecognized_screen',
                           'source': 'review_pagination.py', 'wait_stage': stage}
        retry = not success and failure.get('retryable') is True and retries < MAX_RECOVERY_ATTEMPTS
        action = ('restart_and_resume' if retry else 'recovered' if success else
                  'retry_limit_reached' if failure.get('retryable') else 'manual_review')
        entry = dict(time=now(), task=task['id'], category=info['category'], attempt=attempt,
                     recovery_attempt=retries + int(retry), action=action, failure=failure,
                     completed=info['completed'], checkpoint=str(run), exit_code=child.returncode)
        with (folder / 'recovery.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps(entry, ensure_ascii=False) + '\n')
        print('[RECOVERY]', action, task['id'], failure.get('type'), flush=True)
        if not retry:
            return child, info
        publish(folder, plan)


def execute(folder,plan,runner=subprocess.run, *, auto_recover=False):
    """Stop on first incomplete/failed task, even if collector returns exit code zero."""
    with run_lock(folder):
        # Prevent two batch supervisors using the same storage concurrently.
        db=Path(plan['tasks'][0]['config']['dataset_db'])
        guard=db.parent/(db.name+'.batch_lock')
        with run_lock(guard):
            for task in plan['tasks']:
                info=inspect_task(folder,task)
                if info['state']=='COMPLETED':
                    print('[TASK_SKIP]',task['id'],info['category'],flush=True); continue
                if task['config'].get('anchor') and info['completed'] < info['target']:
                    raise ValueError('Automatic location switching was removed; start a new batch at the current app location')
                run=task_dir(folder,task)
                with run_lock(run):
                    if not (run/'checkpoint.sqlite3').exists():
                        cp=Checkpoint(run,task['config']); cp.close()
                print('[TASK_START]',task['id'],info['category'],flush=True)
                # The child owns its run lock.
                command = [sys.executable, '-X', 'utf8', '-m', 'shopeefood.collection']
                command.extend(['--resume', str(run.resolve())])
                child, info = collect_task(folder, plan, task, command, info, runner, auto_recover)
                if child.returncode != 0 or info['completed'] < info['target']:
                    print('[BATCH_PAUSED]',task['id'],info['reason'],'exit=',child.returncode,flush=True)
                    publish(folder,plan)
                    return 1
                # Zero exit also verifies the existing collector's sync/export succeeded.
                atomic_json(run/'task_done.json',{'completed_at':now(),'completed':info['completed']})
                publish(folder,plan)
            print('[BATCH_DONE]',folder,flush=True)
            publish(folder,plan)
            return 0


def main():
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--config',type=Path)
    group.add_argument('--resume',type=Path)
    group.add_argument('--status',type=Path)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--auto-recover', action='store_true', help='Restart transient failures up to three times per task')
    p.add_argument('--restaurants',type=int)
    p.add_argument('--max-reviews',type=int)
    p.add_argument('--category',action='append',help='Select an exact configured label; repeat to select multiple')
    args=p.parse_args()
    if not args.config and (args.dry_run or args.restaurants is not None or args.max_reviews is not None or args.category):
        p.error('Overrides and --dry-run require --config; resume uses frozen manifest')
    try:
        if args.status:
            folder=args.status.resolve(); print(json.dumps(snapshot(folder,read_plan(folder)),ensure_ascii=False,indent=2)); return 0
        if args.resume:
            folder=args.resume.resolve(); plan=read_plan(folder)
        else:
            root,plan=make_plan(args.config,args.restaurants,args.max_reviews,args.category)
            if args.dry_run:
                print(json.dumps(plan,ensure_ascii=False,indent=2)); return 0
            folder=root/'batches'/datetime.now().strftime('batch_%Y%m%d_%H%M%S_%f')
            folder.mkdir(parents=True,exist_ok=False); atomic_json(folder/'manifest.json',plan)
        print('[BATCH]',folder,flush=True)
        return execute(folder,plan,auto_recover=args.auto_recover)
    except KeyboardInterrupt:
        print('[BATCH_STOP] Interrupted; resume manually after checking child process',flush=True); return 130
    except (OSError,ValueError,RuntimeError) as exc:
        print('[BATCH_STOP]',str(exc),file=sys.stderr,flush=True); return 1

if __name__=='__main__': sys.exit(main())
