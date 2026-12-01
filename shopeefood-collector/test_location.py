import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET
from location_ui import home_address, map_button, gps_button, suggestions, bounds, select_current_location
from location_verifier import observed, verify_detail
from location_manager import LocationManager
from checkpoint import Checkpoint, atomic_json
from dataset_manager import DatasetManager
import task_manager as tm
from collector_mvp import Capture

A={'id':'a','name':'A','latitude':10.79,'longitude':106.69}
B={'id':'b','name':'B','latitude':10.83,'longitude':106.70}

def node(parent, b, text='', click=False, cls='android.view.ViewGroup', **extra):
    return ET.SubElement(parent,'node',{'package':'com.deliverynow','visible-to-user':'true','enabled':'true','clickable':str(click).lower(),'class':cls,'bounds':b,'text':text,**extra})

def fixture(state, name='Old place'):
    r=ET.Element('hierarchy'); p=node(r,'[0,0][1080,2274]')
    if state=='home':
        p.set('resource-id','com.deliverynow:id/main_view'); node(p,'[0,2100][100,2200]','Home'); a=node(p,'[21,84][1059,144]',click=True); node(a,'[53,84][1028,144]',name,cls='android.widget.TextView')
    elif state=='location':
        node(p,'[126,96][965,177]','Địa chỉ giao hàng'); node(p,'[95,235][1017,280]','Tìm vị trí'); node(p,'[996,105][1059,168]',click=True)
    else:
        node(p,'[147,91][933,172]','Chọn địa chỉ')
        node(p,'[0,0][1080,2274]',click=True,**{'content-desc':'Bản đồ trên Google'})
        node(p,'[928,1101][1049,1224]',click=True)
        node(p,'[34,1394][1080,1455]','Địa chỉ gợi ý')
        view = node(p,'[0,1487][1080,2200]',cls='android.widget.ScrollView')
        row = node(view,'[0,1487][1080,1671]',click=True)
        node(row,'[81,1519][303,1561]',name,cls='android.widget.TextView')
        node(row,'[81,1579][991,1641]','Test address',cls='android.widget.TextView')
    return r

class Tests(unittest.TestCase):
    def test_ui_flow(self):
        class C:
            capture=None
            i=0
            states=[fixture('home'),fixture('location'),fixture('select'),fixture('select','New place'),fixture('home','New place')]
            taps=[]
            def root(self): return self.states[self.i]
            def tap(self,n): self.taps.append(bounds(n)); self.i+=1
        c=C(); clock=[0]
        def sleep(s): clock[0]+=s
        select_current_location(c,sleep=sleep,clock=lambda:clock[0])
        self.assertEqual(c.taps,[(21,84,1059,144),(996,105,1059,168),(928,1101,1049,1224),(81,1519,303,1561)])
        self.assertGreaterEqual(clock[0],5)
    def test_ambiguous_ui(self):
        r=fixture('location'); node(r[0],'[997,106][1058,167]',click=True); self.assertIsNone(map_button(r))
        self.assertIsNone(gps_button(fixture('home')))
    def test_gps_command(self):
        with patch('location_manager.subprocess.run',return_value=SimpleNamespace(stdout='OK\n')) as run:
            LocationManager().set_location(10.79,106.69)
            self.assertEqual(run.call_args.args[0][-2:],['106.690000','10.790000'])
    def test_coordinate_gate(self):
        self.assertIsNone(observed('latitude=10&latitude=11&longitude=106'))
        self.assertIsNone(observed('latitude=nan&longitude=106'))
        self.assertEqual(observed('latitude=10.79&longitude=106.69&secret=x'),{'latitude':10.79,'longitude':106.69})
        request={'kind':'detail','event':'request','id':'a','request_location':observed('latitude=10.79&longitude=106.69')}
        self.assertEqual(verify_detail([request],{'id':'a'},0,A,100)['distance_m'],0)
        for ev,anchor in [([],A),([request],B)]:
            with self.assertRaises(RuntimeError): verify_detail(ev,{'id':'a'},0,anchor,100)
    def test_capture_whitelist(self):
        with tempfile.TemporaryDirectory() as t:
            c=Capture(Path(t)); c.observe_location=True
            c.accept('detail',{'eventType':'request','eventData':{'id':'d','method':'GET','url':'https://api-buyer.shopeefood.vn/api/v1/sdp/1/detail?latitude=10.79&longitude=106.69&token=private'}})
            self.assertEqual(c.events[0]['request_location'],{'latitude':10.79,'longitude':106.69}); self.assertNotIn('private',str(c.events))
    def test_plan_reuse_and_provenance(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); (root/'locations.yaml').write_text('locations:\n- {id: a, name: A, latitude: 10.79, longitude: 106.69}\n- {id: b, name: B, latitude: 10.83, longitude: 106.70}',encoding='utf-8')
            cfg=root/'config.yaml'; cfg.write_text('location: {enabled: true, config_file: locations.yaml}\ncollection: {categories: [Trà Sữa, Cơm], restaurants_per_task: 1, max_reviews: 200}',encoding='utf-8')
            _,plan=tm.make_plan(cfg); self.assertEqual([x['config']['anchor']['id'] for x in plan['tasks']],['a','a','b','b']); self.assertEqual(len(tm.make_plan(cfg,location_ids=['b'])[1]['tasks']),2)
            folder=root/'batch'; folder.mkdir(); atomic_json(folder/'manifest.json',plan); flags=[]
            def runner(argv,check):
                flags.append(('--reuse-app' in argv,'--reuse-location' in argv)); run=Path(argv[-1]); cp=Checkpoint(run); a=cp.begin(); rid=str(len(flags)); anchor=cp.config['anchor']; evidence={'location_id':anchor['id'],'anchor_latitude':anchor['latitude'],'anchor_longitude':anchor['longitude'],'observed_latitude':anchor['latitude'],'observed_longitude':anchor['longitude'],'distance_m':0}; ts='2026-11-30T00:00:00+00:00'
                cp.commit(a,'COMPLETED',{'restaurant_id':rid,'location_evidence':evidence},{'restaurant_id':rid,'name':'Test','collected_at':ts,'category_ids':[]},[{'restaurant_id':rid,'review_id':str(i+1),'review_text':'sample','collected_at':ts} for i in range(200)]); cp.finish(a,'COMPLETED','target_reached'); cp.close()
                dm=DatasetManager(plan['tasks'][0]['config']['dataset_db']); dm.sync_checkpoint(run); dm.sync_checkpoint(run); dm.close(); return SimpleNamespace(returncode=0)
            self.assertEqual(tm.execute(folder,plan,runner),0); self.assertEqual(flags,[(False,False),(True,True),(True,False),(True,True)])
            dm=DatasetManager(plan['tasks'][0]['config']['dataset_db']); self.assertEqual(dm.db.execute('SELECT count(*) FROM collection_context').fetchone()[0],4); dm.export(root/'out'); self.assertTrue((root/'out/collection_context.csv').exists()); dm.close()

if __name__=='__main__': unittest.main()
