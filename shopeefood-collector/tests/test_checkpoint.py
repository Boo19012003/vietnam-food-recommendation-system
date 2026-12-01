import csv
import json
import tempfile
import unittest
from pathlib import Path
from shopeefood.checkpoint import Checkpoint, classify, detail_row, review_rows, run_lock
from shopeefood.parser import normalize_body
from shopeefood.capture import Capture, wait_pair


def event(kind, phase, eid, **kwargs):
    return {'kind':kind,'event':phase,'id':eid,'received_at':'2026-11-30T01:00:00+00:00',**kwargs}


def sample(rid='123', n=230):
    detail=event('detail','response','d',status=200,body_state='projected',body={'restaurant_id':rid,'name':'Test shop','category_ids':[1]})
    events=[event('detail','request','d',path=f'/api/v1/sdp/{rid}/detail'), detail]
    for page, ids in [(1,range(1,n+1)),(2,range(n-10,n+1))]:
        eid=f'r{page}'
        events.extend([event('reviews','request',eid,body={'merchant_id':rid,'page_num':page}),event('reviews','response',eid,status=200,body_state='projected',body={'reviews':[{'restaurant_id':rid,'review_id':str(i),'review_text':'sample','rating':5} for i in ids],'has_more':page==1,'total':n})])
    return events,detail


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.cfg={'min_reviews':200,'max_reviews':300,'restaurants':2}
    def tearDown(self): self.tmp.cleanup()
    def test_resume_and_export(self):
        with run_lock(self.root):
            cp=Checkpoint(self.root,self.cfg); a=cp.begin()
            events,d=sample(); store=detail_row(events,d,a,0); snapshot,rows=review_rows(events,'123',2,a,300)
            self.assertEqual(len(rows),230); self.assertEqual(snapshot['unique_reviews'],230)
            self.assertEqual(classify({**snapshot,'stop_reason':'api_has_no_more'},len(rows)),'COMPLETED')
            cp.commit(a,'COMPLETED',{'restaurant_id':'123','status':'COMPLETED'},store,rows)
            cp.current(a,'Other','456'); cp.close()  # simulate process ending before finish/export
        with run_lock(self.root):
            cp=Checkpoint(self.root); self.assertEqual(cp.known_ids(),{'123'}); self.assertEqual(cp.completed_count(),1)
            b=cp.begin(); self.assertEqual(cp.db.execute('select state from attempts where id=?',(a,)).fetchone()[0],'INTERRUPTED')
            events,d=sample('456',40); store=detail_row(events,d,b,0); snap,rows=review_rows(events,'456',2,b,300)
            self.assertEqual(classify({**snap,'stop_reason':'api_has_no_more'},len(rows)),'SKIPPED')
            cp.commit(b,'SKIPPED',{'restaurant_id':'456','status':'SKIPPED'})
            cp.finish(b,'PAUSED','test'); stats=cp.export(); self.assertEqual(stats['unique_reviews'],230)
            self.assertEqual(cp.known_ids(),{'123','456'}); self.assertEqual(cp.completed_count(),1)
            with (self.root/'processed/reviews.csv').open(encoding='utf-8-sig',newline='') as f: self.assertEqual(len(list(csv.DictReader(f))),230)
            cp.close()
    def test_partial_and_cap(self):
        events,d=sample(n=330); snap,rows=review_rows(events,'123',2,1,300)
        self.assertEqual(len(rows),300); self.assertEqual(snap['unique_reviews'],330)
        self.assertEqual(classify({**snap,'stop_reason':'review_loading_timeout'},len(rows)),'PARTIAL')
        self.assertEqual(classify({**snap,'stop_reason':'target_reached'},len(rows)),'COMPLETED')
        self.assertEqual(classify({'stop_reason':'api_has_no_more','pages':[1,3]},40),'PARTIAL')
    def test_confirmed_end_with_page_gaps(self):
        result={'stop_reason':'api_has_no_more','pages':[1,3,5], 'has_more':False,'pending_next_page':False}
        self.assertEqual(classify(result,40),'SKIPPED')
        self.assertEqual(classify({**result,'pending_next_page':True},40),'PARTIAL')
    def test_bad_pair(self):
        events,d=sample(); events[0]['path']='/api/v1/sdp/999/detail'
        with self.assertRaises(RuntimeError): detail_row(events,d,1,0)
        events[3]['body']['reviews'][0]['restaurant_id']='999'
        with self.assertRaises(RuntimeError): review_rows(events,'123',2,1,300)
    def test_lock(self):
        with run_lock(self.root):
            with self.assertRaises(RuntimeError):
                with run_lock(self.root): pass
    def test_capture_pair(self):
        cap=Capture(self.root/'events')
        req={'id':'test','method':'POST','url':'https://gappapi.deliverynow.vn/api/v5/feedback/get_other_feedback_by_merchant_id','body':{'merchant_id':123,'page_num':1}}
        res={'id':'test','statusCode':200,'body':{'code':0,'data':{'has_more':False,'total':1,'user_feedbacks':[{'id':1,'merchant_id':123,'message':'sample','merchant_rate':5}]}}}
        cap.accept('reviews',{'eventType':'response','eventData':res}); cap.accept('reviews',{'eventType':'request','eventData':req})
        self.assertEqual(wait_pair(cap,'reviews',0,'123',timeout=1)['body']['total'],1)
        self.assertEqual(len(list(cap.dir.glob('*.json'))),2)

if __name__=='__main__': unittest.main()
