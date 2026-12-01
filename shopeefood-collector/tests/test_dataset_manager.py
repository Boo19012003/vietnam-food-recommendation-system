import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from shopeefood.checkpoint import Checkpoint
from shopeefood.parser import RESTAURANT_FIELDS, REVIEW_FIELDS, save_csv
from shopeefood.dataset import DatasetManager
from shopeefood.config import load_config
from shopeefood import collection

T='2026-11-30T10:00:00+07:00'
def store(rid='1',name='Test',ts=T):
    return {'restaurant_id':rid,'name':name,'category_ids':[1],'collected_at':ts,'source_file':'detail.json'}
def review(rid='1',vid='1',text='good',ts=T):
    return {'restaurant_id':rid,'review_id':vid,'review_text':text,'collected_at':ts,'source_file':'review.json','source_page':1}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.dm=DatasetManager(self.root/'dataset.sqlite3')
    def tearDown(self): self.dm.close(); self.tmp.cleanup()
    def csvs(self,stores,rows):
        a,b=self.root/'old_restaurants.csv',self.root/'old_reviews.csv'
        save_csv(a,stores,RESTAURANT_FIELDS); save_csv(b,rows,REVIEW_FIELDS)
        return a,b

    def test_category_is_saved_and_backfilled_from_checkpoint_config(self):
        run = self.root / 'run'
        run.mkdir()
        checkpoint = Checkpoint(run, {
            'category': 'Bún, Mì, Phở', 'restaurants': 1,
            'min_reviews': 1, 'max_reviews': 1,
        })
        try:
            attempt = checkpoint.begin()
            checkpoint.commit(attempt, 'COMPLETED', {'restaurant_id': '1'},
                              {**store(), 'category': 'Other'}, [review()])
            restaurant, reviews = checkpoint.db.execute(
                'SELECT restaurant, reviews FROM results'
            ).fetchone()
            self.assertEqual(json.loads(restaurant)['category'], 'Bún, Mì, Phở')
            self.assertEqual(json.loads(reviews)[0]['category'], 'Bún, Mì, Phở')
            # Simulate data already saved and synced before the category field was added.
            with checkpoint.db:
                checkpoint.db.execute('UPDATE results SET restaurant=?, reviews=?',
                                      (json.dumps(store()), json.dumps([review()])))
            checkpoint.export()
            self.dm.import_csv(*self.csvs([store()], [review()]))
            self.dm.sync_checkpoint(run)
            self.dm.sync_checkpoint(run)
            self.dm.export(self.root / 'out')
            for folder in (run / 'processed', self.root / 'out'):
                for name in ('restaurants.csv', 'reviews.csv'):
                    with (folder / name).open(encoding='utf-8-sig', newline='') as stream:
                        self.assertEqual([row['category'] for row in csv.DictReader(stream)],
                                         ['Bún, Mì, Phở'])
        finally:
            checkpoint.close()

    def test_import_idempotent_and_orphan_recovery(self):
        a,b=self.csvs([store()],[review(),review(vid='2',text=''),review(rid='2')])
        self.dm.import_csv(a,b); self.dm.import_csv(a,b)
        stats=self.dm.export(self.root/'out'); self.assertEqual(stats['unique_reviews'],3); self.assertEqual(stats['orphan_reviews'],1); self.assertEqual(self.dm.count_reviews('1'),1); self.assertEqual(self.dm.count_reviews('2'),0)
        a,b=self.csvs([store('2')],[]); self.dm.import_csv(a,b)
        self.assertEqual(self.dm.export(self.root/'out')['orphan_reviews'],0)
        self.assertEqual(self.dm.count_reviews('2'),1)
    def test_timestamp_and_privacy(self):
        a,b=self.csvs([store(name='new',ts='2026-11-30T04:00:00+00:00')],[review(text='new 0912345678',ts='2026-11-30T04:00:00+00:00')]); self.dm.import_csv(a,b)
        a,b=self.csvs([store(name='old')],[review(text='old')]); self.dm.import_csv(a,b)
        self.assertEqual(json.loads(self.dm.db.execute('select payload from restaurants').fetchone()[0])['name'],'new')
        self.assertEqual(json.loads(self.dm.db.execute('select payload from reviews').fetchone()[0])['review_text'],'new [PHONE]')
    def test_bad_csv_rolls_back(self):
        a,b=self.csvs([store()],[review(),review(vid='bad')])
        with self.assertRaises(ValueError): self.dm.import_csv(a,b)
        self.assertEqual(self.dm.db.execute('select count(*) from restaurants').fetchone()[0],0)
    def test_checkpoint_recovery_multiple_runs(self):
        for j in range(2):
            folder=self.root/f'run{j}'; folder.mkdir()
            cp=Checkpoint(folder,{'restaurants':2,'min_reviews':1,'max_reviews':3}); attempt=cp.begin()
            cp.commit(attempt,'COMPLETED',{'restaurant_id':'1'},store(),[review(vid=str(j+1))])
            cp.commit(attempt,'SKIPPED',{'restaurant_id':'2'}); cp.close()
            self.assertEqual(self.dm.sync_checkpoint(folder),1); self.dm.sync_checkpoint(folder)
        self.assertEqual(self.dm.count_reviews('1'),2); self.assertEqual(self.dm.count_reviews('2'),0)
        self.assertEqual(self.dm.export(self.root/'out')['unique_reviews'],2)
    def test_config_validation(self):
        path=self.root/'config.yaml'; path.write_text('project:\n  output_dir: data\ncollection:\n  max_reviews: 300\n',encoding='utf-8')
        self.assertEqual(load_config(path),{'output_dir':str(self.root/'data'),'max_reviews':300})
        for bad in ['collection:\n  max_reviews: true\n','collection:\n  max_reviews: 300\n  max_reviews: 200\n','storage:\n  unknown: 1\n']:
            path.write_text(bad,encoding='utf-8')
            with self.assertRaises(ValueError): load_config(path)
    def test_cli_override_and_completed_resume(self):
        path=self.root/'config.yaml'; path.write_text('project:\n  output_dir: runs\ncollection:\n  restaurants_per_task: 5\n  max_reviews: 300\nstorage:\n  database: dataset.sqlite3\n  export_dir: global\n',encoding='utf-8')
        def simulate(args,output,cp,dataset):
            self.assertEqual(args.restaurants,1); self.assertEqual(args.max_reviews,200)
            attempt=cp.begin(); cp.commit(attempt,'COMPLETED',{'restaurant_id':'1'},store(),[review(vid=str(i+1)) for i in range(200)]); cp.finish(attempt,'COMPLETED','test')
        with patch('sys.argv',['shopeefood.collection','--config',str(path),'--restaurants','1','--max-reviews','200']),patch('shopeefood.collection.run',side_effect=simulate): collection.main()
        run=next((self.root/'runs').glob('run_*'))
        # Real run() must return before importing uiautomator2 when complete.
        with patch('sys.argv',['shopeefood.collection','--resume',str(run)]): collection.main()
        self.assertEqual(self.dm.count_reviews('1'),200)

if __name__=='__main__': unittest.main()
