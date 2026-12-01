"""Bounded UI pagination using already normalized, authorized capture events."""
import time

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
    current = read()
    if not current['responses']:
        raise RuntimeError('No matching review response after filter selection')
    idle = 0
    swipes = 0
    reported = None
    review_screens = {'REVIEW_TOP', 'DETAIL_OR_SCROLLED'}
    root = c.wait(review_screens)
    while True:
        total = current['total']
        loading = c.review_loading(root)
        if not loading and not current['pending_next_page']:
            status = f"unique={current['unique_reviews']}/{max_reviews} pages={current['pages']} has_more={current['has_more']} total={total}"
            if status != reported:
                print(f"[PROGRESS] {status}", flush=True)
                reported = status
            if total is not None and total < MIN_REVIEWS and total >= current['unique_reviews']:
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
        before = current
        if not loading and not current['pending_next_page']:
            current = read()
            if current['has_more'] is False or current['unique_reviews'] > before['unique_reviews']:
                idle = 0
                continue
            if not current['pending_next_page']:
                c.scroll()
                swipes += 1
                root = c.wait(review_screens)
        loading_deadline = None
        while True:
            loading = c.review_loading(root)
            current = read()
            pending = current['pending_next_page']
            has_new_reviews = current['unique_reviews'] > before['unique_reviews']
            if not loading and (
                current['has_more'] is False
                or (not pending and (loading_deadline is None or has_new_reviews))
            ):
                break
            if loading_deadline is None:
                print('[LOADING] Đang tải review', flush=True)
                loading_deadline = time.monotonic() + loading_timeout
            remaining = loading_deadline - time.monotonic()
            if remaining <= 0:
                return {**current, 'stop_reason': 'review_loading_timeout', 'swipes': swipes}
            time.sleep(min(.4, remaining))
            remaining = loading_deadline - time.monotonic()
            if remaining > 0:
                root = c.wait(review_screens, timeout=remaining)
        if loading_deadline is not None:
            root = c.wait(review_screens)
        if current['has_more'] is False or current['unique_reviews'] >= max_reviews:
            continue
        if has_new_reviews:
            idle = 0
        else:
            after = c.review_viewport(root)
            idle = idle + 1 if after == viewport else 0
    return {**current, 'stop_reason': reason, 'swipes': swipes}
