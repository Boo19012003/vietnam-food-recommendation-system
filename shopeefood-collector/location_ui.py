"""Address UI selection for authorized emulator testing. No network replay."""
import re
import time
import unicodedata

APP = 'com.deliverynow'


def nodes(root):
    return [n for n in root.iter('node') if n.get('package') == APP and n.get('visible-to-user') == 'true']


def bounds(n):
    a = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', n.get('bounds',''))
    if not a: return None
    x,y,X,Y = map(int,a.groups())
    return (x,y,X,Y) if x<X and y<Y else None


def clickable(n):
    return n.get('clickable') == 'true' and n.get('enabled') == 'true' and bounds(n) is not None


def norm(s):
    return ' '.join(unicodedata.normalize('NFC',s or '').split())


def labels(n):
    return [norm(x.get('text')) for x in nodes(n) if norm(x.get('text'))]


def unique(items):
    return items[0] if len(items)==1 else None


def location_screen(root):
    ns=nodes(root); ts={norm(n.get('text')) for n in ns}
    if 'Địa chỉ giao hàng' in ts and 'Tìm vị trí' in ts: return 'LOCATION'
    if 'Chọn địa chỉ' in ts and (any(n.get('content-desc')=='Bản đồ trên Google' for n in ns) or 'Địa chỉ gợi ý' in ts): return 'SELECT_LOCATION'
    return None


def width(root):
    return max((b[2] for n in nodes(root) if (b:=bounds(n))),default=0)


def home_address(root):
    ns=nodes(root); w=width(root)
    if not w or not any(n.get('resource-id')==APP+':id/main_view' for n in ns) or 'Home' not in labels(root): return None
    candidates=[]
    for n in ns:
        if not clickable(n) or n.get('class')!='android.view.ViewGroup': continue
        x,y,X,Y=bounds(n)
        if x<=.08*w and X-x>=.85*w and .04*w<=y<=.13*w and .025*w<=Y-y<=.09*w and len(labels(n))==1:
            candidates.append(n)
    return unique(candidates)


def map_button(root):
    if location_screen(root)!='LOCATION': return None
    w=width(root); title=unique([n for n in nodes(root) if norm(n.get('text'))=='Địa chỉ giao hàng'])
    if title is None or not bounds(title): return None
    _,ty,tx,TY=bounds(title)
    return unique([n for n in nodes(root) if clickable(n) and n.get('class')=='android.view.ViewGroup' and not labels(n) and not n.get('content-desc') and (b:=bounds(n))[0]>=tx and b[0]>=.85*w and ty<= (b[1]+b[3])/2 <=TY and b[2]-b[0]<=.13*w])


def gps_button(root):
    if location_screen(root)!='SELECT_LOCATION': return None
    w=width(root); header=unique([n for n in nodes(root) if norm(n.get('text'))=='Địa chỉ gợi ý'])
    if header is None or not bounds(header): return None
    top=bounds(header)[1]
    return unique([n for n in nodes(root) if clickable(n) and n.get('class')=='android.view.ViewGroup' and not labels(n) and not n.get('content-desc') and (b:=bounds(n))[0]>=.82*w and .07*w<=b[2]-b[0]<=.15*w and .07*w<=b[3]-b[1]<=.15*w and 0<top-b[3]<.28*w])


def suggestion_view(root):
    """Find the list sibling of the header wrapper, as in the supplied XML."""
    if location_screen(root)!='SELECT_LOCATION': return None
    h=unique([n for n in nodes(root) if norm(n.get('text'))=='Địa chỉ gợi ý'])
    if h is None or not bounds(h): return None
    parents={c:p for p in root.iter('node') for c in p}
    # Search only nearby header ancestors, not unrelated screen content.
    branch=h
    for _ in range(4):
        parent=parents.get(branch)
        if parent is None: break
        views=[n for n in parent if n is not branch and n in nodes(n) and n.get('class')=='android.widget.ScrollView' and bounds(n) and bounds(n)[1]>=bounds(h)[3]]
        if views: return unique(views)
        branch=parent
    return None


def is_loading(root):
    return any(n.get('resource-id') == APP+':id/progress_bar_spinner'
               for n in nodes(root))


def main_texts(row):
    """Find name/address sibling TextViews, outside nested clickable subplaces."""
    pairs=[]
    def walk(n):
        direct=[k for k in n if k.get('class')=='android.widget.TextView'
                and k in nodes(k) and norm(k.get('text')) and bounds(k)]
        if len(direct)==2:
            a,b=sorted(direct,key=lambda k:bounds(k)[1]); ab,bb=bounds(a),bounds(b)
            if ab[3]<=bb[1] and ab[0]==bb[0]: pairs.append((a,b))
        for child in n:
            if not clickable(child): walk(child)
    walk(row)
    return unique(pairs)


def suggestion_target(row):
    pair=main_texts(row)
    return pair[0] if pair is not None else None


def suggestions(root):
    """Return main address rows, excluding their clickable subplaces."""
    if is_loading(root): return []
    view=suggestion_view(root)
    if view is None: return []
    x,y,X,Y=bounds(view); w=X-x
    candidates=[]
    for n in nodes(view):
        if n is view or not clickable(n) or n.get('class')!='android.view.ViewGroup': continue
        b=bounds(n)
        if b[0]<x or b[2]>X or b[1]<y or b[3]>Y or b[2]-b[0]<.85*w: continue
        candidates.append(n)
    candidates=[n for n in candidates if not any(k is not n and k in n.iter('node') for k in candidates)]
    candidates.sort(key=lambda n:bounds(n)[1]); rows=[]
    if not candidates or bounds(candidates[0])[1]-y>.06*w: return []
    for n in candidates:
        pair=main_texts(n)
        if pair is None:
            if not rows: return []
            break
        if rows and bounds(n)[1]<bounds(rows[-1][0])[3]: return []
        rows.append((n,tuple(norm(k.get('text')) for k in pair)))
    return rows


def select_current_location(c, *, wait_seconds=5, timeout=30, sleep=time.sleep, clock=time.monotonic):
    """Keep the independent Detail coordinate gate in the collector unchanged."""
    def check():
        if c.capture is not None: c.capture.check(0)
    def wait_for(fn, deadline, stage):
        loading = False
        while clock()<deadline:
            check()
            root = c.root()
            if stage in {'gps_button', 'return_home'} and is_loading(root):
                if not loading:
                    message = 'Đang tải Home' if stage == 'return_home' else 'Đang tải bản đồ'
                    print(f'[LOCATION_LOADING] {message}', flush=True)
                loading = True
                sleep(.5)
                if stage == 'gps_button':
                    deadline = clock() + timeout
                continue
            loading = False
            value = fn(root)
            if value is not None: return root,value
            sleep(.5)
        raise RuntimeError(f'Location UI timeout: {stage}')
    def click(node, stage):
        check(); print(f'[LOCATION_UI] {stage} bounds={bounds(node)}',flush=True); c.tap(node)
    _,address=wait_for(home_address,clock()+timeout,'home_address'); click(address,'home_address')
    _,button=wait_for(map_button,clock()+timeout,'map_button'); click(button,'map_button')
    root,button=wait_for(gps_button,clock()+timeout,'gps_button')
    before=suggestions(root); before_first=before[0][1] if before else None
    click(button,'gps_button')
    started=clock(); deadline=started+timeout; previous=None; last_log=None; saw_loading=False
    while clock()<deadline:
        check(); root=c.root()
        if is_loading(root):
            if not saw_loading: print('[LOCATION_LOADING] GPS spinner visible',flush=True)
            saw_loading=True; previous=None; sleep(.5); continue
        rows=suggestions(root)
        view=suggestion_view(root); state=location_screen(root) or 'UNKNOWN'
        first=rows[0][1] if rows else None
        # Only the first row matters; other rows can load asynchronously.
        status=(state,view is not None,len(rows),first==before_first if first else None)
        if status!=last_log:
            print(f'[LOCATION_WAIT] screen={state} list_found={view is not None} rows={len(rows)} first_unchanged={status[3]}',flush=True); last_log=status
        if first is not None and first==previous and clock()-started>=wait_seconds:
            print('[LOCATION_SUGGESTIONS]', 'unchanged' if first==before_first else 'updated',flush=True)
            target=suggestion_target(rows[0][0])
            if target is None: raise RuntimeError('Address title not recognized')
            click(target,'first_suggestion_title'); break
        previous=first; sleep(1)
    else:
        raise RuntimeError(f'No stable first location suggestion; last={last_log}. Inspect current UI; no address selected.')
    root,_=wait_for(home_address,clock()+timeout,'return_home')
    print('[LOCATION_SELECTED] Returned to Home; awaiting Detail verification',flush=True)
    return root
