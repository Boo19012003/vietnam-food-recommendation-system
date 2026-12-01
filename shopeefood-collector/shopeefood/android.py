"""Android connection, UI recognition, and navigation."""
import re
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET

from .restaurant_pagination import CATEGORY_LABELS, bounds, category_snapshot, category_viewport, key
from .tab_detector import active_restaurant_tab

APP = 'com.deliverynow'
CATEGORY_RANKING = 'Bán chạy'
RESTAURANT_SCREENS = {'DETAIL', 'REVIEW_TOP', 'DETAIL_OR_SCROLLED'}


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


def review_loading(root):
    for node in nodes(root):
        for label in (text(node), node.get('content-desc', '')):
            normalized = unicodedata.normalize('NFC', label).casefold()
            if ' '.join(normalized.split()).rstrip('.…') == 'đang tải':
                return True
    return False


def screen(root):
    ns = nodes(root)
    ts = {text(n) for n in ns}
    ds = {n.get('content-desc') for n in ns}
    if popup(root) is not None: return 'POPUP'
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


class NavigationError(RuntimeError):
    pass


class RecoverableNavigationError(NavigationError):
    pass


class AppNotForeground(NavigationError):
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
            current = screen(r)
            if current == 'LAUNCHER':
                raise AppNotForeground('Mở ShopeeFood và vào trang chủ trước khi chạy collector')
            retry = disconnect_retry_button(r)
            if retry is not None:
                if not retried:
                    print('[RETRY] Mất kết nối mạng, đang chờ tải lại trang', flush=True)
                    self.tap(retry)
                    retried = True
            elif not self.dismiss_popup(r):
                loading = 'REVIEW_LOADING' in states and review_loading(r)
                if (loading or current in states) and (ready is None or ready(r)):
                    return r
            time.sleep(min(.7, max(0, end - time.monotonic())))
        if retried:
            raise RecoverableNavigationError('Trang chưa tải lại sau khi bấm Thử lại')
        current = screen(self.root())
        if current == 'LAUNCHER':
            raise AppNotForeground('Mở ShopeeFood và vào trang chủ trước khi chạy collector')
        error = RecoverableNavigationError if current in {
            'HOME', 'CATEGORY', 'DETAIL', 'REVIEW_TOP', 'DETAIL_OR_SCROLLED'
        } and current not in states else NavigationError
        raise error('Unexpected screen or loading timeout: '+current)

    def click_text(self,r,label):
        r = self.wait({screen(r)})
        found=[n for n in nodes(r) if text(n)==label]
        if len(found)!=1: raise RuntimeError('Missing or ambiguous UI label: '+label)
        self.tap(found[0])

    def open_restaurant(self, name):
        detail_screens = {'DETAIL', 'REVIEW_TOP'}
        mark = None
        for attempt in range(2):
            root = self.wait({'CATEGORY'}, ready=lambda root: category_viewport(root) is not None)
            viewport, candidates = category_snapshot(root)
            candidate = next((item for item in candidates if key(item.name) == key(name)), None)
            if candidate is None:
                raise NavigationError(f'Không còn thấy thẻ quán {name!r} trong danh sách')

            parents = {child: parent for parent in root.iter('node') for child in parent}
            card = candidate.node
            scroll = category_viewport(root)
            while card is not scroll and (
                card.get('clickable') != 'true' or card.get('enabled') != 'true'
            ):
                card = parents[card]
            card_bounds = bounds(card)
            if card is scroll or card_bounds is None:
                raise NavigationError(f'Không xác định được thẻ bấm của quán {name!r}')

            title_bounds = bounds(candidate.node)
            areas = (viewport, card_bounds, title_bounds)
            left, top = max(b[0] for b in areas), max(b[1] for b in areas)
            right, bottom = min(b[2] for b in areas), min(b[3] for b in areas)
            if right - left < 2 or bottom - top < 2:
                raise NavigationError(f'Tên quán {name!r} nằm ngoài phần thẻ đang hiển thị')
            point = ((left + right) // 2, (top + bottom) // 2)

            if self.capture is not None:
                if mark is None:
                    mark = self.capture.mark()
                elif self.has_detail_request(mark):
                    raise NavigationError(f'Đã thấy request chi tiết của {name!r}, giao diện vẫn ở danh mục')
            print(f'[RESTAURANT_TAP] attempt={attempt + 1} name={name!r} '
                  f'point={point} card={card_bounds} viewport={viewport}', flush=True)
            self.d.click(*point)
            try:
                return self.wait(detail_screens), mark
            except AppNotForeground:
                raise
            except NavigationError as error:
                current_root = self.root()
                current = screen(current_root)
                if current in detail_screens:
                    return current_root, mark
                if current == 'CATEGORY' and self.has_detail_request(mark):
                    raise NavigationError(
                        f'Đã thấy request chi tiết của {name!r}, giao diện vẫn ở danh mục; '
                        f'point={point}, card={card_bounds}, viewport={viewport}'
                    ) from error
                if current == 'UNKNOWN' or (current == 'CATEGORY' and attempt == 1):
                    foreground = self.d.app_current().get('package')
                    packages = {node.get('package') for node in current_root.iter('node')}
                    system_ui_only = packages == {'com.android.systemui'}
                    if foreground == APP or (
                        current == 'UNKNOWN' and system_ui_only
                        and foreground in {None, 'com.android.systemui'}
                    ):
                        self.restart_app(f'ShopeeFood không phản hồi sau khi mở {name!r}; '
                                         f'screen={current}, attempts={attempt + 1}')
                        raise RecoverableNavigationError(f'Đã mở lại ShopeeFood sau khi không mở được {name!r}') from error
                    raise NavigationError(f'Không mở được {name!r}; screen={current}, '
                                          f'foreground={foreground}, point={point}') from error
                if current != 'CATEGORY':
                    raise

    def has_detail_request(self, mark):
        if self.capture is None:
            return False
        return any(event['kind'] == 'detail' and event['event'] == 'request'
                   for event in self.capture.check(0)[mark:])

    def restart_app(self, reason):
        if self.capture is not None:
            self.capture.check(0)
        print(f'[APP_RESTART] {reason}', flush=True)
        self.d.app_start(APP, stop=True, wait=True)

    def open_category(self,label):
        for attempt in range(4):
            r=self.wait({'HOME'},timeout=90 if attempt == 0 else 25,
                        ready=lambda root: category_strip(root) is not None)
            strip=category_strip(r)
            found=[n for n in strip.iter('node') if text(n)==label]
            if len(found)==1:
                self.tap(found[0])
                self.select_category_best_sellers()
                return
            x1,y1,x2,y2=box(strip); y=(y1+y2)//2
            self.d.swipe(int(x1+.85*(x2-x1)),y,int(x1+.15*(x2-x1)),y,.03); time.sleep(1)
        raise NavigationError('Category not found in bounded attempts')

    def select_category_best_sellers(self):
        def ranking_tab(root):
            tabs = [
                node for node in nodes(root)
                if node.get('content-desc') == CATEGORY_RANKING and node.get('clickable') == 'true'
                and node.get('enabled') == 'true' and bounds(node)
            ]
            return tabs[0] if len(tabs) == 1 else None

        def visible_names(root):
            if category_viewport(root) is None:
                return ()
            return tuple(card.name for card in category_snapshot(root)[1])

        root = self.wait({'CATEGORY'}, ready=lambda root: bool(visible_names(root)))
        tab = ranking_tab(root)
        if tab is None:
            raise NavigationError('Không xác định được tab Bán chạy của danh mục')
        baseline = visible_names(root)
        previous = None
        self.tap(tab)

        def ranking_ready(root):
            nonlocal previous
            tab = ranking_tab(root)
            names = visible_names(root)
            # Some app versions expose no selected state on the ranking tabs.
            stable = bool(names and names == previous)
            previous = names
            return bool(tab is not None and stable and (
                tab.get('selected') == 'true' or names != baseline
            ))

        try:
            self.wait({'CATEGORY'}, ready=ranking_ready)
        except NavigationError as error:
            raise NavigationError('Chưa xác nhận được danh sách Bán chạy sau khi chọn tab') from error

    def tap_in_app_back(self, root, state):
        expected = (21, 89, 105, 173) if state == 'CATEGORY' else (32, 89, 95, 152)
        buttons = [
            node for node in nodes(root)
            if node.get('clickable') == 'true' and node.get('enabled') == 'true'
            and (node.get('content-desc') in {'Quay lại', 'Back'}
                 or (node.get('class') == 'android.view.ViewGroup' and bounds(node) == expected
                     and not node.get('content-desc') and not text(node)))
        ]
        if len(buttons) != 1:
            raise NavigationError('Không xác định được nút quay lại trong ShopeeFood')
        self.tap(buttons[0])

    def start_category(self, label):
        root = self.wait(RESTAURANT_SCREENS | {'HOME', 'CATEGORY'}, timeout=8)
        state = screen(root)
        if state == 'LAUNCHER':
            raise NavigationError('Mở ShopeeFood và vào trang chủ trước khi chạy collector')
        if state in RESTAURANT_SCREENS:
            root = self.leave_restaurant(root, state)
            state = screen(root)
        if state == 'CATEGORY':
            if any(text(node) == label and bounds(node) == (147, 91, 1017, 172)
                   for node in nodes(root)):
                self.select_category_best_sellers()
                return
            self.tap_in_app_back(root, state)
            try:
                self.wait({'HOME'})
            except RecoverableNavigationError as error:
                raise NavigationError('Đã bấm quay lại một lần nhưng chưa xác nhận được trang chủ ShopeeFood') from error
        self.open_category(label)

    def leave_restaurant(self, root, state):
        destinations = {'CATEGORY', 'HOME'}
        self.tap_in_app_back(root, state)
        try:
            if state == 'DETAIL':
                return self.wait(destinations)
            root = self.wait(destinations | {'DETAIL'})
            if screen(root) == 'DETAIL':
                self.tap_in_app_back(root, 'DETAIL')
                return self.wait(destinations)
            return root
        except RecoverableNavigationError as error:
            root = self.root()
            current = screen(root)
            if current in destinations:
                return root
            if current not in RESTAURANT_SCREENS or self.d.app_current().get('package') != APP:
                raise NavigationError('Không xác nhận được màn hình ShopeeFood sau khi quay lại') from error
            self.restart_app(f'ShopeeFood vẫn ở {current} sau khi bấm quay lại')
            try:
                return self.wait({'HOME'})
            except RecoverableNavigationError as restart_error:
                raise NavigationError('Chưa xác nhận được trang chủ sau khi mở lại ShopeeFood') from restart_error

    def return_to_category(self, label):
        root = self.wait(RESTAURANT_SCREENS | {'CATEGORY', 'HOME'})
        state = screen(root)
        if state in RESTAURANT_SCREENS:
            root = self.leave_restaurant(root, state)
        if screen(root) == 'HOME':
            self.open_category(label)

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
