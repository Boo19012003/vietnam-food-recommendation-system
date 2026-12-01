"""Verify only the observed coordinate parameters, never persist other query values."""
import math
from urllib.parse import parse_qs


def coords(lat,lon):
    if type(lat) not in (int,float) or type(lon) not in (int,float) or not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
        raise ValueError('Invalid coordinates')
    return {'latitude':float(lat),'longitude':float(lon)}


def observed(query):
    try:
        values=parse_qs(query,keep_blank_values=True,max_num_fields=100)
        if any(len(values.get(k,[]))!=1 for k in ('latitude','longitude')): return None
        return coords(float(values['latitude'][0]),float(values['longitude'][0]))
    except (ValueError,TypeError,OverflowError): return None


def distance_m(a,b):
    lat1,lat2=map(math.radians,(a['latitude'],b['latitude']))
    dy=lat2-lat1; dx=math.radians(b['longitude']-a['longitude'])
    h=math.sin(dy/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(dx/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,max(0,h))))


def verify_detail(events, detail, mark, anchor, tolerance):
    req=[e for e in events[mark:] if e.get('kind')=='detail' and e.get('event')=='request' and e.get('id')==detail['id']]
    if len(req)!=1 or not req[0].get('request_location'): raise RuntimeError('Location unverified: missing Detail request coordinates')
    actual=req[0]['request_location']; delta=distance_m(anchor,actual)
    if delta>tolerance: raise RuntimeError(f'Location mismatch: {delta:.0f} m > {tolerance} m; stop for manual review')
    print(f'[LOCATION_VERIFIED] {anchor["id"]} delta={delta:.1f}m',flush=True)
    return {'location_id':anchor['id'],'anchor_latitude':anchor['latitude'],'anchor_longitude':anchor['longitude'],'observed_latitude':actual['latitude'],'observed_longitude':actual['longitude'],'distance_m':round(delta,2)}
