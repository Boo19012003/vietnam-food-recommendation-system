"""Bounded UI pagination using already normalized, authorized capture events."""
import time

from .android import AppNotForeground, NavigationError, review_loading, screen

DEFAULT_MAX_REVIEWS = 300
DEFAULT_MAX_SWIPES = 120
MIN_REVIEWS = 200


def progress(events, restaurant_id, mark):
    rid = str(restaurant_id)
    # A response can arrive after the filter switch for an earlier request.
    # Use request positions, not response timestamps, to scope the session.
    requests = {e['id']: e for e in events[mark:]
                if e.get('kind') == 'reviews' and e.get('event') == 'request'
                and str((e.get('body') or {}).get('merchant_id')) == rid}
    ids, pages, response_ids = set(), set(), set()
    last = None
    total = None
    for e in events[mark:]:
        if e.get('kind') != 'reviews' or e.get('event') != 'response':
            continue
        req = requests.get(e.get('id'))
        if req is None:
            continue
        if e.get('status') != 200 or e.get('body_state') != 'projected':
            raise RuntimeError('Review response failed validation; stop')
        body = e.get('body') or {}
        page = (req.get('body') or {}).get('page_num')
        if not isinstance(page, (str, int)) or isinstance(page, bool) or not str(page).isdigit():
            raise RuntimeError('Missing/invalid page_num; stop')
        page = int(page)
        if not isinstance(body.get('reviews'), list):
            raise RuntimeError('Invalid normalized review list; stop')
        for row in body['reviews']:
            if str(row.get('restaurant_id') or rid) != rid or not row.get('review_id'):
                raise RuntimeError('Review merchant/id mismatch; stop')
            ids.add(str(row['review_id']))
        pages.add(page)
        response_ids.add(e['id'])
        if last is None or page >= last[0]:
            last = (page, body.get('has_more'))
        count = body.get('total')
        if isinstance(count, (int, str)) and str(count).isascii() and str(count).isdigit():
            total = int(count)
    latest_page = last[0] if last else 0
    pending_pages = (
        str(request['body'].get('page_num'))
        for request_id, request in requests.items()
        if request_id not in response_ids
    )
    return {'unique_reviews': len(ids), 'pages': sorted(pages),
            'has_more': last[1] if last else None, 'responses': len(response_ids),
            'total': total,
            'pending_next_page': any(
                page.isascii() and page.isdigit() and int(page) > latest_page
                for page in pending_pages
            )}


def collect_reviews(c, capture, restaurant_id, mark, max_reviews=DEFAULT_MAX_REVIEWS,
                    max_swipes=DEFAULT_MAX_SWIPES, idle_limit=3, loading_timeout=20):
    """Use UI only; don't replay network requests or retry access errors."""
    if min(max_reviews, max_swipes, idle_limit, loading_timeout) <= 0:
        raise ValueError('Limits must be positive')
    last_event_count = -1
    snapshot = None

    def read():
        nonlocal last_event_count, snapshot
        # Capture.check() raises on access/auth/rate-limit responses.
        events = capture.check(0)
        if len(events) != last_event_count:
            snapshot = progress(events, restaurant_id, mark)
            last_event_count = len(events)
        return snapshot
    review_screens = {'REVIEW_TOP', 'DETAIL_OR_SCROLLED', 'REVIEW_LOADING', 'UNKNOWN'}

    def settle(previous=None):
        started = time.monotonic()
        deadline = started + loading_timeout
        # Allow the loading label or the next request to appear after a UI action.
        observe_until = started + min(2, loading_timeout / 2)
        completed_pages = set(previous['pages']) if previous is not None else set()
        wait_stage = 'unrecognized_screen'
        reported_stage = None
        while time.monotonic() < deadline:
            try:
                root = c.wait(review_screens, timeout=deadline - time.monotonic())
            except AppNotForeground:
                raise
            except NavigationError:
                return None, read(), 'unrecognized_screen'
            current = read()
            now = time.monotonic()
            new_pages = set(current['pages']) - completed_pages
            if new_pages:
                completed_pages.update(new_pages)
                # Repeated responses for an already observed page do not extend the UI deadline.
                deadline = now + loading_timeout
            loading = review_loading(root)
            pending = current['pending_next_page']
            unknown = screen(root) == 'UNKNOWN'
            updated = previous is not None and current['responses'] > previous['responses']
            if not loading and not unknown and not pending and current['responses'] and (
                updated or now >= observe_until
            ):
                return root, current, None
            if unknown and not loading:
                wait_stage = 'unrecognized_screen'
            elif pending or not current['responses']:
                wait_stage = 'waiting_response'
            elif loading:
                wait_stage = 'loading_indicator'
            if (pending or loading or unknown) and wait_stage != reported_stage:
                print(f"[REVIEW_WAIT] stage={wait_stage} pages={current['pages']}", flush=True)
                reported_stage = wait_stage
            time.sleep(min(.4, max(0, deadline - time.monotonic())))
        return None, read(), wait_stage

    root, current, wait_stage = settle()
    idle = 0
    swipes = 0
    reported = None
    while root is not None:
        total = current['total']
        status = (
            f"unique={current['unique_reviews']}/{max_reviews} min_required={MIN_REVIEWS} "
            f"pages={current['pages']} has_more={current['has_more']} reported_total={total}"
        )
        if status != reported:
            print(f"[PROGRESS] {status}", flush=True)
            reported = status
        if total is not None and current['unique_reviews'] <= total < MIN_REVIEWS:
            reason = 'below_minimum_reviews'; break
        if current['unique_reviews'] >= max_reviews:
            reason = 'target_reached'; break
        if current['has_more'] is False:
            reason = 'api_has_no_more'; break
        if idle >= idle_limit:
            reason = 'no_new_reviews'; break
        if swipes >= max_swipes:
            reason = 'swipe_limit'; break

        viewport = c.review_viewport(root)
        previous = current
        c.scroll(max_swipes=2, steps=5)
        swipes += 1
        root, current, wait_stage = settle(previous)
        if root is not None:
            progressed = current['unique_reviews'] > previous['unique_reviews']
            idle = 0 if progressed or c.review_viewport(root) != viewport else idle + 1
    else:
        return {**current, 'stop_reason': 'review_loading_timeout',
                'wait_stage': wait_stage, 'swipes': swipes}
    return {**current, 'stop_reason': reason, 'swipes': swipes}
