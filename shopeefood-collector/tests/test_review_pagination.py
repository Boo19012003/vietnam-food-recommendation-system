import unittest
from unittest.mock import patch
from xml.etree.ElementTree import fromstring

from shopeefood.checkpoint import classify
from shopeefood.review_pagination import collect_reviews


READY = fromstring('<hierarchy />')
LOADING = fromstring(
    '<hierarchy><node package="com.deliverynow" visible-to-user="true" '
    'content-desc="Đang tải…" /></hierarchy>'
)


def page(number, first, count):
    request = dict(kind='reviews', event='request', id=str(number),
                   body=dict(merchant_id='1', page_num=number))
    response = dict(kind='reviews', event='response', id=str(number),
                    status=200, body_state='projected',
                    body=dict(total=381, has_more=True, reviews=[
                        dict(review_id=str(review_id))
                        for review_id in range(first, first + count)
                    ]))
    return [request, response]


class ReviewPaginationTests(unittest.TestCase):
    def test_response_gets_a_separate_ui_deadline(self):
        class Session:
            elapsed = 0

            def wait(self, states, timeout):
                return LOADING if self.elapsed < 1.2 else READY

            def check(self, mark):
                events = page(1, 1, 30)
                return events if self.elapsed >= .8 else events[:1]

            def sleep(self, seconds):
                self.elapsed += seconds

        session = Session()
        with patch('shopeefood.review_pagination.time.monotonic', lambda: session.elapsed), \
             patch('shopeefood.review_pagination.time.sleep', session.sleep), \
             patch('shopeefood.review_pagination.screen', return_value='REVIEW_TOP'):
            result = collect_reviews(session, session, '1', 0, max_reviews=30, loading_timeout=1)

        self.assertGreater(session.elapsed, 1)
        self.assertEqual(result['stop_reason'], 'target_reached')
        self.assertEqual(result['unique_reviews'], 30)

    def test_waits_after_filter_and_after_scroll(self):
        class Session:
            elapsed = 0
            scrolled_at = None

            def wait(self, states, timeout):
                if self.scrolled_at is None:
                    return LOADING if self.elapsed < 3 else READY
                return LOADING if self.elapsed < self.scrolled_at + 2 else READY

            def check(self, mark):
                events = page(1, 1, 30) if self.elapsed >= 1 else []
                if self.scrolled_at is not None:
                    elapsed = self.elapsed - self.scrolled_at
                    if elapsed >= 2.5:
                        events += page(2, 31, 170)
                    elif elapsed >= 1:
                        events += page(2, 31, 170)[:1]
                return events[mark:]

            def review_viewport(self, root):
                return ()

            def scroll(self, *, max_swipes, steps):
                assert self.scrolled_at is None
                self.scrolled_at = self.elapsed

            def sleep(self, seconds):
                self.elapsed += seconds

        session = Session()
        with patch('shopeefood.review_pagination.time.monotonic', lambda: session.elapsed), \
             patch('shopeefood.review_pagination.time.sleep', session.sleep), \
             patch('shopeefood.review_pagination.screen', return_value='REVIEW_TOP'):
            result = collect_reviews(session, session, '1', 0, max_reviews=200)

        self.assertGreaterEqual(session.scrolled_at, 3)
        self.assertEqual(result['pages'], [1, 2])
        self.assertEqual(result['total'], 381)
        self.assertEqual(result['unique_reviews'], 200)
        self.assertEqual(result['stop_reason'], 'target_reached')
        self.assertEqual(classify(result, result['unique_reviews']), 'COMPLETED')

    def test_filter_timeout_stops_without_scrolling(self):
        class Session:
            elapsed = 0

            def wait(self, states, timeout):
                return LOADING

            def check(self, mark):
                events = page(1, 1, 30)
                if self.elapsed >= .8:
                    events += [dict(event, id='duplicate-page-1') for event in page(1, 1, 30)]
                return events

            def sleep(self, seconds):
                self.elapsed += seconds

        session = Session()
        with patch('shopeefood.review_pagination.time.monotonic', lambda: session.elapsed), \
             patch('shopeefood.review_pagination.time.sleep', session.sleep):
            result = collect_reviews(session, session, '1', 0, loading_timeout=1)

        self.assertEqual(result['stop_reason'], 'review_loading_timeout')
        self.assertEqual(result['wait_stage'], 'loading_indicator')
        self.assertEqual(result['responses'], 2)
        self.assertAlmostEqual(session.elapsed, 1)
        self.assertEqual(result['swipes'], 0)
        self.assertEqual(classify(result, result['unique_reviews']), 'PARTIAL')
