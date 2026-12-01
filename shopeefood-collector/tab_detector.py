"""Detect active restaurant tab from Android XML, without screen coordinates."""
import re


def active_restaurant_tab(root):
    labels = {'Thực đơn': 'MENU', 'Đánh giá': 'REVIEWS'}

    def bounds(node):
        values = re.findall(r'-?\d+', node.get('bounds', ''))
        return tuple(map(int, values)) if len(values) == 4 else None

    parents = {child: parent for parent in root.iter('node') for child in parent}
    candidates = {}
    for node in root.iter('node'):
        label = node.get('text', '').strip()
        if (label not in labels or node.get('package') != 'com.deliverynow'
                or node.get('visible-to-user') != 'true'):
            continue
        parent = parents.get(node)
        if parent is None or parent.get('clickable') != 'true':
            continue
        group = parents.get(parent)
        pb = bounds(parent)
        if group is None or pb is None:
            continue
        x1, y1, x2, y2 = pb
        width, height = x2-x1, y2-y1
        if width <= 0 or height <= 0:
            continue
        marked = False
        for child in parent:
            cb = bounds(child)
            if cb is None or child.get('visible-to-user') != 'true':
                continue
            a,b,c,d = cb
            if (not child.get('text') and not child.get('content-desc')
                    and child.get('class') in ('android.view.ViewGroup', 'android.view.View')
                    and c-a >= .85*width and 0 < d-b <= .12*height
                    and abs(y2-d) <= max(3, .1*height)
                    and abs(x1-a) <= .1*width and abs(x2-c) <= .1*width):
                marked = True
        candidates.setdefault(group, []).append((labels[label], marked))
    results = []
    for group in candidates.values():
        if len(group) == 2 and {x[0] for x in group} == {'MENU', 'REVIEWS'}:
            active = [name for name, marked in group if marked]
            if len(active) == 1:
                results.append(active[0])
    return results[0] if len(results) == 1 else None
