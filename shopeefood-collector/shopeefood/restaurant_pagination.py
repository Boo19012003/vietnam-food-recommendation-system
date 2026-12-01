"""Bounded restaurant discovery using the observed category UI.
No direct network requests. Run only on traffic/data you are permitted to collect.
Works with Controller.root(), Controller.wait(), Controller.d and Controller.tap().
"""
from dataclasses import dataclass
import re
import time
import unicodedata

APP = 'com.deliverynow'
CATEGORY_LABELS = {'Gợi ý', 'Bán chạy', 'Đánh giá', 'Giao nhanh'}
NOTICE = ('sắp đóng cửa', 'đã đóng cửa', 'tạm đóng cửa', 'xem thêm')
DEFAULT_RESTAURANTS = 50
MAX_RESTAURANTS = 100
DEFAULT_MAX_LIST_SWIPES = 500
DEFAULT_LIST_IDLE_LIMIT = 5


def label(node):
    return ' '.join(unicodedata.normalize('NFC', node.get('text', '')).split())


def key(name):
    return ' '.join(unicodedata.normalize('NFC', name).split()).casefold()


def bounds(node):
    nums = re.findall(r'-?\d+', node.get('bounds', ''))
    if len(nums) != 4:
        return None
    a, b, c, d = map(int, nums)
    return (a, b, c, d) if a < c and b < d else None


def visible(node):
    return node.get('package') == APP and node.get('visible-to-user') == 'true'


def inside_center(inner, outer):
    if not inner or not outer:
        return False
    x, y = (inner[0]+inner[2])/2, (inner[1]+inner[3])/2
    return outer[0] < x < outer[2] and outer[1] < y < outer[3]


@dataclass
class Candidate:
    name: str
    node: object


def category_viewport(root):
    scrolls = [node for node in root.iter('node') if visible(node)
               and node.get('class') == 'android.widget.ScrollView'
               and node.get('scrollable') == 'true' and bounds(node)]
    return scrolls[0] if len(scrolls) == 1 else None


def category_snapshot(root):
    """Return list viewport and visible name nodes. Fail closed on ambiguous UI."""
    nodes = [n for n in root.iter('node') if visible(n)]
    if not CATEGORY_LABELS.issubset({n.get('content-desc') for n in nodes}):
        raise RuntimeError('Category tabs not recognized; stop')
    scroll = category_viewport(root)
    if scroll is None:
        raise RuntimeError('Category list viewport missing or ambiguous; stop')
    viewport = bounds(scroll)
    found = {}
    for parent in scroll.iter('node'):
        if not visible(parent):
            continue
        children = list(parent)
        for i, row in enumerate(children):
            if not visible(row):
                continue
            texts = [label(n) for n in row if visible(n) and label(n)]
            # Both sample XMLs contain score and distance as siblings.
            if not (any(re.fullmatch(r'[0-5](?:[.,]\d+)?', t) for t in texts)
                    and any(re.fullmatch(r'\d+(?:[.,]\d+)?\s*(?:km|m)', t, re.I) for t in texts)):
                continue
            names = [n for n in children[:i] if visible(n) and n.get('class') == 'android.widget.TextView' and label(n)]
            if not names:
                continue
            node = names[-1]
            name = label(node)
            if key(name).startswith(NOTICE) or not inside_center(bounds(node), viewport):
                continue
            found.setdefault(key(name), Candidate(name, node))
    candidates = sorted(found.values(), key=lambda c: bounds(c.node)[1])
    return viewport, candidates


def fingerprint(candidates):
    # Positions matter: a scroll can move the list without revealing a new name yet.
    return tuple((key(c.name), bounds(c.node)) for c in candidates)


class RestaurantNavigator:
    def __init__(self, max_list_swipes=DEFAULT_MAX_LIST_SWIPES,
                 idle_limit=DEFAULT_LIST_IDLE_LIMIT, max_visits=2 * MAX_RESTAURANTS,
                 settle_timeout=5.0, poll_interval=.5):
        if min(max_list_swipes, idle_limit, max_visits, settle_timeout, poll_interval) <= 0:
            raise ValueError('Navigation limits must be positive')
        self.max_list_swipes = max_list_swipes
        self.idle_limit = idle_limit
        self.max_visits = max_visits
        self.settle_timeout = settle_timeout
        self.poll_interval = poll_interval
        self.seen_names = set()
        self.seen_ids = set()
        self.list_swipes = 0
        self.visits = 0
        self.idle = 0
        self.stop_reason = None

    def register_id(self, restaurant_id):
        if not isinstance(restaurant_id, (str, int)) or isinstance(restaurant_id, bool) or not str(restaurant_id).isdigit() or int(restaurant_id) <= 0:
            raise ValueError('Invalid restaurant_id')
        rid = str(restaurant_id)
        if rid in self.seen_ids:
            return False
        self.seen_ids.add(rid)
        return True

    def next_candidate(self, controller, capture=None):
        """Find a new visible card before scrolling to the next viewport.
        Returns Candidate or None (see stop_reason). A name is a temporary key.
        Caller must validate the actual ID from a successful detail response.
        """
        def check():
            if capture is not None:
                capture.check(0)  # existing receiver detects access/auth/429

        def snap():
            check()
            return category_snapshot(controller.wait({'CATEGORY'}))

        if self.visits >= self.max_visits:
            self.stop_reason = 'visit_limit'
            return None
        self.stop_reason = None
        _, cards = snap()
        if self.visits == 0 and not cards:
            deadline = time.monotonic() + self.settle_timeout
            while not cards and time.monotonic() < deadline:
                time.sleep(self.poll_interval)
                _, cards = snap()
        while True:
            for c in cards:
                k = key(c.name)
                if k not in self.seen_names:
                    self.seen_names.add(k)
                    self.visits += 1
                    self.idle = 0
                    print(f'[DISCOVERY] visit={self.visits} name={c.name}', flush=True)
                    return c
            if self.list_swipes >= self.max_list_swipes:
                self.stop_reason = 'list_swipe_limit'
                return None
            if self.idle >= self.idle_limit:
                self.stop_reason = 'no_new_visible_restaurants'
                return None
            before = fingerprint(cards)
            check()
            # Advance one viewport at a time so each set of cards can be inspected.
            controller.scroll(max_swipes=1, steps=55)
            self.list_swipes += 1
            end = time.monotonic()+self.settle_timeout
            previous = None
            while True:
                time.sleep(self.poll_interval)
                _, cards = snap()
                fp = fingerprint(cards)
                # Require two consecutive nonempty identical snapshots when changed.
                if cards and fp != before and fp == previous:
                    break
                if time.monotonic() >= end:
                    break
                previous = fp
            if cards and fingerprint(cards) != before:
                self.idle = 0
            else:
                self.idle += 1
            print(f'[LIST_SCROLL] {self.list_swipes}/{self.max_list_swipes} visible={len(cards)} idle={self.idle}/{self.idle_limit}', flush=True)

    def summary(self):
        return {'visits': self.visits, 'unique_restaurant_ids': len(self.seen_ids),
                'list_swipes': self.list_swipes, 'stop_reason': self.stop_reason}
