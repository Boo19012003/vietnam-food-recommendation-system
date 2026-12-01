"""Local receiver and pairing for normalized capture events."""
import base64
import gzip
import io
import json
import re
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .checkpoint import atomic_json
from .parser import normalize_body

DETAIL = re.compile(r'/api/v1/sdp/\d+/detail')
REVIEWS = '/api/v5/feedback/get_other_feedback_by_merchant_id'
MAX_BODY = 8 * 1024 * 1024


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


class CaptureTimeout(RuntimeError):
    pass


class TemporaryServerError(RuntimeError):
    pass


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
