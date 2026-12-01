import unittest
from unittest.mock import Mock, patch
from xml.etree.ElementTree import fromstring

from shopeefood.android import AppNotForeground, Controller, NavigationError, RecoverableNavigationError
from shopeefood.restaurant_pagination import Candidate


class StartCategoryTests(unittest.TestCase):
    def test_restarts_once_when_review_screen_does_not_close(self):
        device = Mock()
        device.app_current.return_value = {'package': 'com.deliverynow'}
        controller = Controller(device)
        stuck = 'DETAIL_OR_SCROLLED'
        with patch.object(controller, 'wait', side_effect=[
            stuck, RecoverableNavigationError(stuck), 'HOME',
        ]), patch.object(controller, 'root', return_value=stuck), \
             patch('shopeefood.android.screen', side_effect=lambda root: root), \
             patch.object(controller, 'tap_in_app_back') as back, \
             patch.object(controller, 'open_category') as open_category:
            controller.start_category('Trà Sữa')

        back.assert_called_once_with(stuck, stuck)
        device.app_start.assert_called_once_with('com.deliverynow', stop=True, wait=True)
        device.press.assert_not_called()
        open_category.assert_called_once_with('Trà Sữa')

    def test_navigates_back_in_the_open_app(self):
        device = Mock()
        controller = Controller(device)
        category = fromstring(
            '<hierarchy><node package="com.deliverynow" visible-to-user="true" '
            'enabled="true" clickable="true" class="android.view.ViewGroup" '
            'bounds="[21,89][105,173]" /></hierarchy>'
        )
        with patch.object(controller, 'wait', side_effect=[category, 'HOME']), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch.object(controller, 'open_category') as open_category:
            controller.start_category('Cơm')

        device.click.assert_called_once_with(63, 131)
        device.press.assert_not_called()
        open_category.assert_called_once_with('Cơm')

    def test_stops_at_launcher_without_opening_app(self):
        device = Mock()
        controller = Controller(device)
        with patch.object(controller, 'wait', return_value='LAUNCHER'), \
             patch('shopeefood.android.screen', side_effect=lambda root: root):
            with self.assertRaisesRegex(NavigationError, 'Mở ShopeeFood'):
                controller.start_category('Cơm')

        self.assertEqual(device.mock_calls, [])

    def test_waits_for_home_without_a_second_back(self):
        device = Mock()
        controller = Controller(device)
        with patch.object(controller, 'wait', side_effect=['CATEGORY', RecoverableNavigationError('still category')]), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch('shopeefood.android.nodes', return_value=[]), \
             patch.object(controller, 'tap_in_app_back') as back:
            with self.assertRaisesRegex(NavigationError, 'chưa xác nhận được trang chủ') as caught:
                controller.start_category('Cơm')
        back.assert_called_once_with('CATEGORY', 'CATEGORY')
        device.press.assert_not_called()
        self.assertNotIsInstance(caught.exception, RecoverableNavigationError)

    def test_stays_in_matching_category(self):
        device = Mock()
        controller = Controller(device)
        category = fromstring(
            '<hierarchy><node package="com.deliverynow" visible-to-user="true" '
            'text="Cơm" bounds="[147,91][1017,172]" /></hierarchy>'
        )
        with patch.object(controller, 'wait', return_value=category), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch.object(controller, 'select_category_best_sellers') as select:
            controller.start_category('Cơm')
        select.assert_called_once_with()
        self.assertEqual(device.mock_calls, [])

    def test_wait_stops_immediately_at_launcher(self):
        controller = Controller(Mock())
        with patch.object(controller, 'root') as root, \
             patch('shopeefood.android.screen', return_value='LAUNCHER'):
            with self.assertRaises(AppNotForeground):
                controller.wait({'HOME'})
        root.assert_called_once_with()

    def test_waits_for_new_stable_ranking_after_tap(self):
        sample = (
            '<hierarchy><node package="com.deliverynow" visible-to-user="true" '
            'content-desc="Bán chạy" selected="false" enabled="true" clickable="true" '
            'bounds="[270,200][540,294]" /></hierarchy>'
        )
        old = fromstring(sample)
        new = fromstring(sample)
        device = Mock()
        controller = Controller(device)

        def wait(states, ready):
            if not device.click.called:
                self.assertTrue(ready(old))
                return old
            self.assertFalse(ready(old))
            self.assertFalse(ready(new))
            self.assertTrue(ready(new))
            return new

        def snapshot(root):
            return None, [Candidate('Old' if root is old else 'New', None)]

        with patch.object(controller, 'wait', side_effect=wait), \
             patch('shopeefood.android.category_viewport', return_value=True), \
             patch('shopeefood.android.category_snapshot', side_effect=snapshot):
            controller.select_category_best_sellers()

        device.click.assert_called_once_with(405, 247)


class OpenRestaurantTests(unittest.TestCase):
    def setUp(self):
        self.device = Mock()
        self.capture = Mock()
        self.capture.mark.return_value = 0
        self.capture.check.return_value = []
        self.controller = Controller(self.device, self.capture)

    def category(self, left):
        return fromstring(f"""
            <hierarchy><node bounds="[0,0][100,100]">
              <node enabled="true" clickable="true" bounds="[0,10][100,50]">
                <node bounds="[{left},20][{left + 20},40]" />
              </node>
            </node></hierarchy>
        """)

    def snapshot(self, root):
        title = root[0][0][0]
        return (0, 0, 100, 100), [Candidate('Quán thử', title)]

    def test_refinds_moved_card_for_one_retry(self):
        old, new = self.category(10), self.category(50)
        calls = [old, RecoverableNavigationError('CATEGORY'), new, 'DETAIL']
        with patch.object(self.controller, 'wait', side_effect=calls), \
             patch.object(self.controller, 'root', return_value=old), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch('shopeefood.android.category_snapshot', side_effect=self.snapshot), \
             patch('shopeefood.android.category_viewport', side_effect=lambda root: root[0]):
            self.assertEqual(self.controller.open_restaurant('Quán thử'), ('DETAIL', 0))
        self.assertEqual([call.args for call in self.device.click.call_args_list], [(20, 30), (60, 30)])
        self.device.app_start.assert_not_called()

    def test_does_not_tap_again_after_detail_request(self):
        root = self.category(10)
        self.capture.check.return_value = [{'kind': 'detail', 'event': 'request'}]
        with patch.object(self.controller, 'wait', side_effect=[root, NavigationError('CATEGORY')]), \
             patch.object(self.controller, 'root', return_value=root), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch('shopeefood.android.category_snapshot', side_effect=self.snapshot), \
             patch('shopeefood.android.category_viewport', return_value=root[0]):
            with self.assertRaisesRegex(NavigationError, 'vẫn ở danh mục'):
                self.controller.open_restaurant('Quán thử')
        self.device.click.assert_called_once()
        self.device.app_start.assert_not_called()

    def test_restarts_frozen_shopeefood(self):
        root = self.category(10)
        self.device.app_current.return_value = {'package': 'com.deliverynow'}
        with patch.object(self.controller, 'wait', side_effect=[root, NavigationError('UNKNOWN')]), \
             patch.object(self.controller, 'root', return_value=root), \
             patch('shopeefood.android.screen', return_value='UNKNOWN'), \
             patch('shopeefood.android.category_snapshot', side_effect=self.snapshot), \
             patch('shopeefood.android.category_viewport', return_value=root[0]):
            with self.assertRaisesRegex(RecoverableNavigationError, 'Đã mở lại ShopeeFood'):
                self.controller.open_restaurant('Quán thử')
        self.device.click.assert_called_once()
        self.device.app_start.assert_called_once_with('com.deliverynow', stop=True, wait=True)

    def test_restarts_after_two_category_taps_without_detail_request(self):
        root = self.category(10)
        self.device.app_current.return_value = {'package': 'com.deliverynow'}
        timeout = NavigationError('CATEGORY')
        with patch.object(self.controller, 'wait', side_effect=[root, timeout, root, timeout]), \
             patch.object(self.controller, 'root', return_value=root), \
             patch('shopeefood.android.screen', return_value='CATEGORY'), \
             patch('shopeefood.android.category_snapshot', side_effect=self.snapshot), \
             patch('shopeefood.android.category_viewport', return_value=root[0]):
            with self.assertRaisesRegex(RecoverableNavigationError, 'Đã mở lại ShopeeFood'):
                self.controller.open_restaurant('Quán thử')
        self.assertEqual(self.device.click.call_count, 2)
        self.device.app_start.assert_called_once_with('com.deliverynow', stop=True, wait=True)
