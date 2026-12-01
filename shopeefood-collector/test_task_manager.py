import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from checkpoint import Checkpoint, atomic_json
from config_loader import load_config, load_batch_config
from dataset_manager import DatasetManager
import task_manager as tm


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.config=self.root/'config.yaml'
        self.config.write_text('project:\n  output_dir: data\ncollection:\n  categories: [Trà Sữa, Cơm]\n  restaurants_per_task: 1\n  max_reviews: 200\nstorage:\n  database: data/dataset.sqlite3\n  export_dir: data/global\n',encoding='utf-8')
        root,self.plan=tm.make_plan(self.config)
        self.folder=root/'batches'/'test'; self.folder.mkdir(parents=True)
        atomic_json(self.folder/'manifest.json',self.plan)
    def tearDown(self): self.temp.cleanup()

    def fake_commit(self, run, rid):
        cp=Checkpoint(run)
        try:
            a=cp.begin(); stamp='2026-11-30T00:00:00+00:00'
            store={'restaurant_id':rid,'name':'Test','collected_at':stamp,'category_ids':[]}
            reviews=[{'restaurant_id':rid,'review_id':str(j+1),'review_text':'good','collected_at':stamp,'source_page':1} for j in range(200)]
            cp.commit(a,'COMPLETED',{'restaurant_id':rid},store,reviews); cp.finish(a,'COMPLETED','target_reached')
        finally: cp.close()

    def test_plan_and_legacy_config(self):
        self.assertEqual([t['config']['category'] for t in self.plan['tasks']],['Trà Sữa','Cơm'])
        self.assertEqual(len({t['config']['dataset_db'] for t in self.plan['tasks']}),1)
        with self.assertRaises(ValueError): load_config(self.config)
        self.config.write_text('collection:\n  category: Trà Sữa\n',encoding='utf-8')
        self.assertEqual(load_batch_config(self.config)['categories'],['Trà Sữa'])
        self.assertEqual(load_config(self.config)['category'],'Trà Sữa')
    def test_invalid_labels_and_limits(self):
        for body in ('categories: []','categories: [Cơm, cơm]','categories: [Cơm, 1]','category: Cơm\n  categories: [Cơm]'):
            self.config.write_text('collection:\n  '+body+'\n',encoding='utf-8')
            with self.assertRaises(ValueError): tm.make_plan(self.config)
    def test_dry_run_no_writes(self):
        other=self.root/'dry.yaml'; other.write_text('project:\n  output_dir: dry\ncollection:\n  categories: [Cơm]\n',encoding='utf-8')
        with patch('sys.argv',['task_manager.py','--config',str(other),'--dry-run','--restaurants','1']),redirect_stdout(StringIO()):
            self.assertEqual(tm.main(),0)
        self.assertFalse((self.root/'dry').exists())
    def test_sequential_and_resume(self):
        calls=[]
        reuse_flags=[]
        def run(argv,check):
            folder=Path(argv[-1]); calls.append(folder.name)
            reuse_flags.append('--reuse-app' in argv)
            if folder.name=='002' and calls.count('002')==1:
                cp=Checkpoint(folder); a=cp.begin(); cp.finish(a,'PARTIAL','review_loading_timeout'); cp.close()
                return SimpleNamespace(returncode=0)
            self.fake_commit(folder,str(int(folder.name)))
            return SimpleNamespace(returncode=0)
        self.assertEqual(tm.execute(self.folder,self.plan,run),1)
        self.assertEqual(calls,['001','002'])
        self.assertEqual(tm.snapshot(self.folder,self.plan)['tasks'][1]['state'],'PARTIAL')
        self.assertEqual(tm.execute(self.folder,tm.read_plan(self.folder),run),0)
        self.assertEqual(calls,['001','002','002'])
        self.assertEqual(reuse_flags,[False,True,False])
        self.assertEqual(tm.snapshot(self.folder,self.plan)['completed_tasks'],2)
        self.assertEqual(tm.execute(self.folder,self.plan,run),0)
        self.assertEqual(len(calls),3)
    def test_child_error_even_after_commit_recover_sync(self):
        calls=[]
        def fail(argv,check):
            path=Path(argv[-1]); calls.append(path.name); self.fake_commit(path,'1')
            return SimpleNamespace(returncode=1)
        self.assertEqual(tm.execute(self.folder,self.plan,fail),1)
        self.assertEqual(calls,['001'])
        self.assertEqual(tm.snapshot(self.folder,self.plan)['tasks'][0]['state'],'SYNC_PENDING')
        # Real child process with completed checkpoint: runs offline, syncs and exports.
        def recover(argv,check):
            path=Path(argv[-1]); calls.append(path.name)
            if path.name=='002': self.fake_commit(path,'2')
            return subprocess.run(argv,check=check,capture_output=True,text=True)
        self.assertEqual(tm.execute(self.folder,self.plan,recover),0)
        dm=DatasetManager(self.plan['tasks'][0]['config']['dataset_db'])
        try:
            self.assertEqual(dm.count_reviews('1'),200); self.assertEqual(dm.count_reviews('2'),200)
        finally: dm.close()
        self.assertEqual(calls,['001','001','002'])
    def test_config_frozen(self):
        self.config.write_text('collection:\n  categories: [Other]\n',encoding='utf-8')
        self.assertEqual(tm.read_plan(self.folder),self.plan)

    def test_recovery_restarts_without_app_reuse(self):
        calls = []

        def run(argv, check):
            folder = Path(argv[-1])
            calls.append((folder.name, '--reuse-app' in argv))
            if len(calls) == 2:
                cp = Checkpoint(folder)
                try:
                    cp.finish(cp.begin(), 'PARTIAL', 'review_loading_timeout')
                finally:
                    cp.close()
            else:
                self.fake_commit(folder, folder.name.lstrip('0'))
            return SimpleNamespace(returncode=0)

        self.assertEqual(tm.execute(self.folder, self.plan, run, auto_recover=True), 0)
        self.assertEqual(calls, [('001', False), ('002', True), ('002', False)])
        entries = (self.folder / 'recovery.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(line)['action'] for line in entries],
                         ['restart_and_resume', 'recovered'])

    def test_recovery_limit_and_manual_ui_stop(self):
        for retryable, expected_calls, final_action in (
            (True, 4, 'retry_limit_reached'), (False, 1, 'manual_review'),
        ):
            with self.subTest(retryable=retryable):
                batch = self.folder / str(retryable)
                calls = []

                def run(argv, check):
                    folder = Path(argv[-1])
                    calls.append(folder.name)
                    cp = Checkpoint(folder)
                    try:
                        attempt = cp.begin()
                        cp.finish(attempt, 'INTERRUPTED', 'RuntimeError')
                    finally:
                        cp.close()
                    attempt_dir = folder / 'attempts' / f'{attempt:04d}'
                    attempt_dir.mkdir(parents=True)
                    atomic_json(attempt_dir / 'stop.json', {'type': 'RuntimeError', 'retryable': retryable})
                    return SimpleNamespace(returncode=1)

                self.assertEqual(tm.execute(batch, self.plan, run, auto_recover=True), 1)
                self.assertEqual(calls, ['001'] * expected_calls)
                entries = (batch / 'recovery.jsonl').read_text(encoding='utf-8').splitlines()
                self.assertEqual(json.loads(entries[-1])['action'], final_action)

    def test_no_advance_on_discovery_pause(self):
        calls=[]
        def run(argv,check):
            folder=Path(argv[-1]); calls.append(folder.name)
            cp=Checkpoint(folder); a=cp.begin(); cp.finish(a,'PAUSED','list_swipe_limit'); cp.close()
            return SimpleNamespace(returncode=0)
        self.assertEqual(tm.execute(self.folder,self.plan,run),1)
        self.assertEqual(calls,['001'])
        self.assertEqual(tm.snapshot(self.folder,self.plan)['tasks'][1]['state'],'PENDING')

if __name__=='__main__': unittest.main()
