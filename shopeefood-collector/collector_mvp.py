"""Bounded, read-only UI/capture pilot. Use only on authorized traffic.
Python 3.10+. pip install uiautomator2
HTTP Toolkit rules: /capture/detail and /capture/reviews on port 8765.
"""
from tab_detector import active_restaurant_tab
from collector_parser import normalize_body
from config_loader import load_config
from dataset_manager import DatasetManager
from checkpoint import Checkpoint, run_lock, atomic_json, detail_row, review_rows, classify
from review_pagination import DEFAULT_MAX_REVIEWS, DEFAULT_MAX_SWIPES, MIN_REVIEWS, collect_reviews
from restaurant_pagination import (
    CATEGORY_LABELS, DEFAULT_LIST_IDLE_LIMIT, DEFAULT_MAX_LIST_SWIPES,
    DEFAULT_RESTAURANTS, MAX_RESTAURANTS, RestaurantNavigator,
)
import argparse
import base64
import gzip
import io
import json
import re
import subprocess
import threading
import time
import traceback
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from location_manager import LocationManager
from location_ui import location_screen, select_current_location
from location_verifier import observed, verify_detail
from location_config import validate_anchor

APP = 'com.deliverynow'
DETAIL = re.compile(r'/api/v1/sdp/\d+/detail')
REVIEWS = '/api/v5/feedback/get_other_feedback_by_merchant_id'
# Conservative field whitelist; adapt after inspecting authorized JSON schema.
FIELDS = set('restaurant_id merchant_id review_id feedback_id page_num page_size rating review_count review_text review_time comment comment_text feedback_text content_text star stars score created_at created_time create_time name restaurant_name address district district_id city city_id cuisine_type category_ids'.split())
MAX_BODY = 8 * 1024 * 1024

def text(n):
    return unicodedata.normalize('NFC', n.get('text', '').strip())

def nodes(root):
    return [n for n in root.iter('node') if n.get('package') == APP and n.get('visible-to-user') == 'true']

def box(n):
    return tuple(map(int, re.findall(r'\d+', n.get('bounds', ''))))

def popup(root):
    # Match the observed modal shape, not a blind click at a fixed coordinate.
    for p in nodes(root):
        children = list(p)
        if any(box(c) == (108,674,972,1754) and c.get('clickable') == 'true' and any(x.get('class') == 'android.widget.ImageView' for x in c.iter('node')) for c in children):
            found = [c for c in children if box(c) == (893,583,972,661) and c.get('clickable') == 'true']
            if len(found) == 1:
                return found[0]
    return None

def disconnect_retry_button(root):
    visible = nodes(root)
    if not any(text(node).startswith('Mất kết nối mạng.') for node in visible):
        return None
    labels = {node for node in visible if text(node) == 'Thử lại'}
    buttons = [
        node for node in visible
        if node.get('clickable') == 'true' and node.get('enabled') == 'true'
        and any(child in labels for child in node)
    ]
    return buttons[0] if len(buttons) == 1 else None


def screen(root):
    ns = nodes(root)
    ts = {text(n) for n in ns}
    ds = {n.get('content-desc') for n in ns}
    if popup(root) is not None: return 'POPUP'
    loc = location_screen(root)
    if loc: return loc
    if CATEGORY_LABELS.issubset(ds): return 'CATEGORY'
    if {'Thực đơn', 'Đánh giá'}.issubset(ts):

        active_tab = active_restaurant_tab(root)

        if active_tab == 'REVIEWS':

            if 'Kèm bình luận' in ts:
                return 'REVIEW_TOP'

            return 'DETAIL_OR_SCROLLED'

        if active_tab == 'MENU':
            return 'DETAIL'

        return 'UNKNOWN'
    if 'Home' in ts and any(n.get('resource-id') == APP + ':id/main_view' for n in ns): return 'HOME'
    if any(n.get('package') == 'com.google.android.apps.nexuslauncher' and text(n) == 'ShopeeFood' for n in root.iter('node')): return 'LAUNCHER'
    return 'UNKNOWN'

def category_strip(root):
    for n in nodes(root):
        if n.get('class') == 'android.widget.HorizontalScrollView' and any(text(c) in {'Freeship Xtra','Giảm 99K','Danh Mục','Trà Sữa','Ăn Chay Sống Khỏe'} for c in n.iter('node')):
            return n
    return None

def decode_body(data):
    b = data.get('body')
    if isinstance(b, dict) and b.get('format') == 'base64':
        raw = base64.b64decode(b['data'], validate=True)
        if len(raw) > MAX_BODY: raise ValueError('body too large')
        h = data.get('headers', {})
        encoding = next((str(v).lower() for k,v in h.items() if k.lower() == 'content-encoding'), '') if isinstance(h, dict) else ''
        if encoding == 'gzip' or raw[:2] == b'\x1f\x8b':
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f: raw = f.read(MAX_BODY+1)
        if len(raw) > MAX_BODY: raise ValueError('decoded body too large')
        return json.loads(raw)
    if isinstance(b, str): return json.loads(b)
    if isinstance(b, (dict, list)): return b
    raise ValueError('unknown body format')

def project(obj, kind):
    """Keep selected scalar fields and nesting, not headers/tokens/profile fields."""
    if isinstance(obj, list):
        return [v for x in obj if isinstance(x,(dict,list)) and (v:=project(x, kind)) not in ({},[])]
    if not isinstance(obj, dict): return {}
    result = {}
    for k, v in obj.items():
        if k.lower() in FIELDS and (kind != 'reviews' or k.lower() not in {'name','restaurant_name','address','district','district_id','city','city_id','cuisine_type','category_ids'}) and (v is None or isinstance(v,(str,int,float,bool)) or (k.lower() == 'category_ids' and isinstance(v,list) and all(isinstance(x,int) for x in v))):
            result[k] = v
        elif isinstance(v,(dict,list)) and k.lower() in {'data','result','results','items','reviews','feedbacks','feedback','restaurant','merchant','restaurant_info','merchant_info','delivery','reply','list','review_list','feedback_list'}:
            z=project(v, kind)
            if z not in ({},[]): result[k]=z
    return result

class Capture:
    def __init__(self, directory):
        self.dir=directory; directory.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock(); self.events=[]; self.requests={}; self.pending={}
    def accept(self, kind, payload):
        et=payload.get('eventType'); d=payload.get('eventData')
        if et not in {'request','response'} or not isinstance(d,dict) or not isinstance(d.get('id'),str): raise ValueError('unexpected event schema')
        eid=d['id']; key=(kind,eid)
        event={'id':eid,'event':et,'kind':kind,'received_at':datetime.now(timezone.utc).isoformat()}
        if et=='request':
            u=urlsplit(d.get('url',''))
            ok=(kind=='detail' and u.hostname=='api-buyer.shopeefood.vn' and d.get('method')=='GET' and DETAIL.fullmatch(u.path)) or (kind=='reviews' and u.hostname=='gappapi.deliverynow.vn' and d.get('method')=='POST' and u.path==REVIEWS)
            if not ok: raise ValueError('not an approved configured endpoint')
            event.update(method=d['method'],path=u.path,host=u.hostname)
            if kind=='detail' and getattr(self,'observe_location',False):
                position=observed(u.query)
                if position is not None: event['request_location']=position
        else: event['status']=d.get('statusCode')
        try:
            body=decode_body(d); event['body']=normalize_body(body, kind, et); event['body_state']='projected' if event['body'] else 'no_known_fields'; event['top_level_keys']=list(body) if isinstance(body,dict) else []
        except Exception: event['body_state']='decode_failed_or_absent'
        with self.lock:
            if et=='request':
                self.requests[key]=event; self._save(event)
                if key in self.pending: self._save(self.pending.pop(key))
            elif key in self.requests: self._save(event)
            else: self.pending[key]=event
    def _save(self,event):
        import hashlib
        token=hashlib.sha256(event['id'].encode()).hexdigest()[:24]
        path=self.dir/f"{event['kind']}_{token}_{event['event']}.json"
        if path.exists(): return
        atomic_json(path, event)
        self.events.append(event); print('[CAPTURE]', event['kind'],event['event'],event.get('status',''),event['body_state'],flush=True)
    def mark(self):
        with self.lock: return len(self.events)
    def check(self, mark=0):
        with self.lock: ev=list(self.events[mark:])
        if any(e['event']=='response' and e.get('status') in {401,403,429} for e in ev): raise RuntimeError('Access/auth/rate limit: stop for manual review')
        return ev
    def wait_response(self, kind, mark, timeout=20):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            ev=self.check(mark)
            for e in ev:
                if e['kind']==kind and e['event']=='response':
                    if not isinstance(e.get('status'),int) or not 200<=e['status']<300: raise RuntimeError('Unexpected response status')
                    if e['body_state']!='projected': raise RuntimeError('Response schema/body needs inspection; no verified fields saved')
                    return e
            time.sleep(.5)
        raise RuntimeError(f'No verified {kind} response; inspect HTTP Toolkit/rules/cache')
    def serve(self):
        capture=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def do_POST(self):
                try:
                    kind=self.path.removeprefix('/capture/')
                    if self.path not in ('/capture/detail','/capture/reviews'): raise ValueError('unknown route')
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=MAX_BODY: raise ValueError('bad body size')
                    capture.accept(kind,json.loads(self.rfile.read(size)))
                    self.send_response(200)
                except Exception:
                    print('[CAPTURE] rejected/unrecognized event',flush=True); self.send_response(400)
                self.end_headers()
        server=ThreadingHTTPServer(('127.0.0.1',8765),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start(); return server

class NavigationError(RuntimeError):
    pass


class RecoverableNavigationError(NavigationError):
    pass


class CaptureTimeout(RuntimeError):
    pass


class TemporaryServerError(RuntimeError):
    pass


class Controller:
    def __init__(self,d,capture=None): self.d=d; self.capture=capture
    def root(self): return ET.fromstring(self.d.dump_hierarchy())
    def tap(self,n):
        a,b,c,e=box(n); self.d.click((a+c)//2,(b+e)//2)
    def dismiss_popup(self, root):
        close = popup(root)
        if close is None:
            return False
        self.tap(close)
        return True

    def wait(self,states,timeout=25,ready=None):
        end=time.monotonic()+timeout
        retried = False
        while time.monotonic()<end:
            if self.capture is not None: self.capture.check(0)
            r=self.root()
            retry = disconnect_retry_button(r)
            if retry is not None:
                if not retried:
                    print('[RETRY] Mất kết nối mạng, đang chờ tải lại trang', flush=True)
                    self.tap(retry)
                    retried = True
            elif not self.dismiss_popup(r) and screen(r) in states and (ready is None or ready(r)):
                return r
            time.sleep(min(.7, max(0, end - time.monotonic())))
        if retried:
            raise RecoverableNavigationError('Trang chưa tải lại sau khi bấm Thử lại')
        current = screen(self.root())
        error = RecoverableNavigationError if current in {
            'HOME', 'CATEGORY', 'DETAIL', 'REVIEW_TOP', 'DETAIL_OR_SCROLLED', 'LAUNCHER'
        } and current not in states else NavigationError
        raise error('Unexpected screen or loading timeout: '+current)

    def click_text(self,r,label):
        r = self.wait({screen(r)})
        found=[n for n in nodes(r) if text(n)==label]
        if len(found)!=1: raise RuntimeError('Missing or ambiguous UI label: '+label)
        self.tap(found[0])
    def open_category(self,label):
        for attempt in range(4):
            r=self.wait({'HOME'},timeout=90 if attempt == 0 else 25,
                        ready=lambda root: category_strip(root) is not None)
            strip=category_strip(r)
            found=[n for n in strip.iter('node') if text(n)==label]
            if len(found)==1:
                self.tap(found[0]); self.wait({'CATEGORY'}); return
            x1,y1,x2,y2=box(strip); y=(y1+y2)//2
            self.d.swipe(int(x1+.85*(x2-x1)),y,int(x1+.15*(x2-x1)),y,.03); time.sleep(1)
        raise NavigationError('Category not found in bounded attempts')

    def start_category(self, label, reuse_app):
        if reuse_app:
            try:
                states = {'HOME', 'CATEGORY', 'DETAIL', 'REVIEW_TOP', 'DETAIL_OR_SCROLLED'}
                for back_count in range(4):
                    state = screen(self.wait(states, timeout=8))
                    if state == 'HOME':
                        self.open_category(label)
                        return
                    if back_count < 3:
                        self.d.press('back')
                raise RecoverableNavigationError('Home not reached after three Back presses')
            except RecoverableNavigationError as error:
                print('[NAVIGATION_RESTART]', str(error), flush=True)
        self.d.app_start(APP, stop=True)
        print('[WAIT] Đang chờ trang Home và thanh danh mục', flush=True)
        self.open_category(label)

    def prepare_anchor(self, anchor, serial, settings, reuse_app):
        # Same home-navigation policy as start_category; no retry on access errors.
        LocationManager(serial).set_location(anchor['latitude'], anchor['longitude'])
        if reuse_app:
            try:
                states={'HOME','CATEGORY','DETAIL','REVIEW_TOP','DETAIL_OR_SCROLLED'}
                for back_count in range(4):
                    if screen(self.wait(states,timeout=8))=='HOME': break
                    if back_count<3: self.d.press('back')
                else: raise NavigationError('Home not reached after three Back presses')
            except NavigationError as error:
                print('[NAVIGATION_RESTART]',str(error),flush=True)
                self.d.app_start(APP,stop=True)
        else: self.d.app_start(APP,stop=True)
        self.wait({'HOME'},timeout=90,ready=lambda root: category_strip(root) is not None)
        select_current_location(self,wait_seconds=settings['settle_seconds'],timeout=settings['verification_timeout'])

    def return_to_category(self, label):
        restaurant_screens = {'DETAIL', 'REVIEW_TOP', 'DETAIL_OR_SCROLLED'}
        destinations = {'CATEGORY', 'HOME'}
        state = screen(self.wait(restaurant_screens | destinations))
        if state in restaurant_screens:
            self.d.press('back')
            next_states = destinations | {'DETAIL'} if state != 'DETAIL' else destinations
            state = screen(self.wait(next_states))
            if state == 'DETAIL':
                self.d.press('back')
                state = screen(self.wait(destinations))
        if state == 'HOME':
            self.open_category(label)

    def review_loading(self, root):
        return any(text(node) == 'Đang tải' for node in nodes(root))

    def review_viewport(self, root):
        return tuple(
            (text(node), node.get('content-desc'), box(node))
            for node in nodes(root)
            if text(node) or node.get('content-desc')
        )

    def scroll(self, max_swipes=8, steps=3):
        if self.capture is not None: self.capture.check(0)
        scroll_view = self.d(packageName=APP, className='android.widget.ScrollView', scrollable=True)
        scroll_view.scroll.vert.toEnd(max_swipes=max_swipes, steps=steps)

        # Previous coordinate-based swipe.
        # width, height = self.d.window_size()
        # x = int(0.52 * width)
        # self.d.swipe(x, int(0.96 * height), x, int(0.08 * height), steps=5)

def adb(serial,*args):
    p=subprocess.run(['adb','-s',serial,*args],capture_output=True,text=True,timeout=15)
    return p.stdout.strip() if p.returncode==0 else ''

def boot(serial,avd):
    if adb(serial,'get-state')!='device':
        if not avd: raise RuntimeError('Emulator offline. Supply --avd NAME')
        port=serial.removeprefix('emulator-')
        if not port.isdigit(): raise RuntimeError('Expected emulator-NNNN serial')
        subprocess.Popen(['emulator','-avd',avd,'-port',port])
    end=time.monotonic()+180
    while time.monotonic()<end:
        if adb(serial,'shell','getprop','sys.boot_completed')=='1':
            if avd and adb(serial,'emu','avd','name').splitlines()[0:1]!=[avd]: raise RuntimeError('Connected AVD name mismatch')
            return
        time.sleep(2)
    raise RuntimeError('Emulator boot timeout')

def wait_pair(capture, kind, mark, rid=None, timeout=20):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        events=capture.check(0)[mark:]
        requests={e['id']:e for e in events if e['kind']==kind and e['event']=='request'}
        for e in events:
            if e['kind']!=kind or e['event']!='response' or e['id'] not in requests: continue
            req=requests[e['id']]
            if rid is not None and str((req.get('body') or {}).get('merchant_id'))!=rid: continue
            if e.get('status') in (502, 503, 504):
                raise TemporaryServerError(f'Temporary HTTP {e["status"]} for {kind}')
            if e.get('status')!=200 or e.get('body_state')!='projected': raise RuntimeError('Unexpected or invalid '+kind+' response')
            return e
        time.sleep(.5)
    raise CaptureTimeout('No verified paired '+kind+' response')


def run(args, output, cp=None, dataset=None):
    navigator=RestaurantNavigator(max_list_swipes=args.max_list_swipes,idle_limit=args.list_idle_limit)
    qualified=cp.completed_count() if cp else 0
    restaurants_per_list_scroll = 5
    next_list_scroll = qualified - qualified % restaurants_per_list_scroll + restaurants_per_list_scroll
    global_skips = 0
    if cp:
        navigator.seen_ids.update(cp.known_ids())
        if qualified>=args.restaurants:
            print('[RESUME] Target already reached; no app launch',flush=True); cp.export(); return
    import uiautomator2 as u2
    attempt=cp.begin() if cp else None
    event_dir=output/'attempts'/f'{attempt:04d}'/'events' if cp else output/'events'
    capture=None; server=None; report=[]; state='INTERRUPTED'; reason='unexpected_stop'
    try:
        capture=Capture(event_dir)
        capture.observe_location=bool(getattr(args,"anchor",None))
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
        anchor = getattr(args, 'anchor', None)
        if anchor and not args.reuse_location:
            c.prepare_anchor(
                anchor,
                args.serial,
                args.location_settings,
                args.reuse_app
            )

            c.wait(
                {'HOME'},
                timeout=30,
                ready=lambda root: category_strip(root) is not None
            )
            c.start_category(
                args.category,
                reuse_app=True
            )
        else:
            c.start_category(
                args.category,
                args.reuse_app
            )

        while qualified<args.restaurants:
            advance_list = qualified >= next_list_scroll
            candidate = navigator.next_candidate(
                c, None if args.ui_only else capture, advance_list=advance_list
            )
            if advance_list:
                next_list_scroll += restaurants_per_list_scroll
            if candidate is None: break
            name=candidate.name; rid=None
            if cp: cp.current(attempt,name)
            print('[OPEN]',name,flush=True)
            detail_mark=capture.mark(); c.tap(candidate.node); r=c.wait({'DETAIL','REVIEW_TOP'})
            if cp:
                detail=wait_pair(capture,'detail',detail_mark)
                store=detail_row(capture.check(0),detail,attempt,detail_mark)
                rid=store['restaurant_id']; cp.current(attempt,name,rid)
                location_evidence = verify_detail(capture.check(0),detail,detail_mark,anchor,args.location_settings['verification_tolerance_meters']) if anchor else None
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
                wait_pair(capture,'reviews',m,rid)
                result=collect_reviews(c,capture,rid,m,max_reviews=args.max_reviews,max_swipes=args.max_swipes,idle_limit=args.idle_limit)
                snapshot,rows=review_rows(capture.check(0),rid,m,attempt,args.max_reviews)
                result={**result,**snapshot,'saved_reviews':len(rows)}
                status=classify(result,len(rows),cp.config['min_reviews'])
                info={'name':name,'restaurant_id':rid,'status':status,**result}
                if location_evidence: info['location_evidence']=location_evidence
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
    import sys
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
    p.add_argument('--reuse-app', action='store_true',
                   help='Try navigating to ShopeeFood Home before restarting the app')
    p.add_argument('--reuse-location',action='store_true',help=argparse.SUPPRESS)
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
                    if explicit(field) and getattr(args,field)!=saved: p.error('Storage differs from checkpoint; use dataset_manager.py sync-run')
                    setattr(args,field,saved)
                if not explicit('toolkit_exe'): args.toolkit_exe=cp.config.get('toolkit_exe')
                args.anchor=cp.config.get('anchor')
                args.location_settings=cp.config.get('location_settings')
                if args.anchor:
                    validate_anchor(args.anchor)
                    from location_config import validate_settings
                    validate_settings(args.location_settings)
            if args.reuse_location and (not args.reuse_app or not getattr(args,'anchor',None)): p.error('Invalid reuse-location flag')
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
