import copy
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
import location_ui as u

import os
FIXTURES=Path(os.environ.get('LOCATION_FIXTURES',Path(__file__).parent/'screens'))
def fixture(name):
    path = FIXTURES / name
    if not path.exists():
        path = FIXTURES / name.replace('(1)', '')
    return ET.parse(path).getroot()

class Tests(unittest.TestCase):
    def test_original(self):
        for name,fn,b in [('home.xml',u.home_address,(21,84,1059,144)),('location(1).xml',u.map_button,(996,105,1059,168)),('select_location(1).xml',u.gps_button,(928,1101,1049,1224))]:
            self.assertEqual(u.bounds(fn(fixture(name))),b)
        self.assertEqual(len(u.suggestions(fixture('select_location(1).xml'))),4)
    def test_map_description_disappears(self):
        r=fixture('select_location(1).xml')
        for n in r.iter('node'):
            if n.get('content-desc')=='Bản đồ trên Google': n.set('content-desc','')
        self.assertEqual(len(u.suggestions(r)),4)
    def test_incomplete_first_row(self):
        r=fixture('select_location(1).xml'); n=u.suggestions(r)[0][0]
        for x in n.iter('node'):
            if '276 Lê Văn Sỹ' in x.get('text',''): x.set('text','')
        self.assertEqual(u.suggestions(r),[])
    def test_first_stable_while_other_rows_change(self):
        old=fixture('select_location(1).xml'); a=copy.deepcopy(old); b=copy.deepcopy(old)
        for r in (a,b):
            row=u.suggestions(r)[0][0]
            next(n for n in row.iter('node') if n.get('text','').startswith('Klever Fruits')).set('text','Test new location')
        next(n for n in u.suggestions(b)[1][0].iter('node') if n.get('text')).set('text','Other updated suggestion')
        home = fixture('home.xml')
        loading_home = copy.deepcopy(home)
        loading_home.append(ET.Element('node', {
            'package': u.APP,
            'resource-id': u.APP + ':id/progress_bar_spinner',
            'visible-to-user': 'true',
        }))
        class C:
            capture=None
            def __init__(self, home_frames):
                self.i = 0
                self.polls = 0
                self.taps = []
                self.home_frames = iter(home_frames)
            def root(self):
                if self.i==3:
                    self.polls+=1; return a if self.polls==1 else b
                if self.i == 4:
                    return next(self.home_frames)
                return [home,fixture('location(1).xml'),old][self.i]
            def tap(self,n): self.taps.append(u.bounds(n)); self.i+=1
        for frames, expected_seconds in (([home], 1), ([loading_home, home], 1.5)):
            with self.subTest(home_loading=len(frames) > 1):
                c = C(frames)
                t = [0]
                def sleep(s): t[0]+=s
                result = u.select_current_location(c,wait_seconds=1,sleep=sleep,clock=lambda:t[0])
                self.assertIs(result, home)
                self.assertEqual(len(c.taps), 4)
                self.assertEqual(c.polls, 2)
                self.assertEqual(t[0], expected_seconds)
    def test_timeout_does_not_select(self):
        old=fixture('select_location(1).xml'); empty=copy.deepcopy(old); view=u.suggestion_view(empty)
        for n in list(view): view.remove(n)
        class C:
            capture=None
            i=0
            def root(self): return [fixture('home.xml'),fixture('location(1).xml'),old,empty][self.i]
            def tap(self,n): self.i+=1
        c=C(); t=[0]
        def sleep(s): t[0]+=s
        with self.assertRaisesRegex(RuntimeError,'No stable first'): u.select_current_location(c,timeout=3,sleep=sleep,clock=lambda:t[0])
        self.assertEqual(c.i,3)

    def test_unchanged_single_suggestion_without_loading(self):
        selection = fixture('new_list_location.xml')
        rows = u.suggestions(selection)
        self.assertGreater(len(rows), 0)
        for row, _ in rows[1:]:
            parent = next(n for n in selection.iter('node') if row in n)
            parent.remove(row)
        home = fixture('home.xml')
        frames = [home, fixture('location(1).xml'), selection, selection, home]

        class Collector:
            capture = None

            def __init__(self):
                self.taps = []

            def root(self):
                return frames[len(self.taps)]

            def tap(self, node):
                self.taps.append(node)

        elapsed = 0

        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds

        collector = Collector()
        result = u.select_current_location(collector, sleep=sleep, clock=lambda: elapsed)
        self.assertIs(result, home)
        self.assertIs(collector.taps[-1], u.suggestion_target(rows[0][0]))
        self.assertEqual(elapsed, 5)
if __name__=='__main__': unittest.main()
