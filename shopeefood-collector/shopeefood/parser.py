"""Normalize authorized webhook data and export per-run CSVs, without raw secrets."""
import csv
import json
import re
from pathlib import Path
from collections import Counter

RESTAURANT_FIELDS = ['restaurant_id','name','category','address','district','district_id','city','city_id','latitude','longitude','cuisine_type','category_ids','rating','review_count','collected_at','source_file']
REVIEW_FIELDS = ['review_id','restaurant_id','category','review_text','rating','review_time','collected_at','source_file','source_page']
# Mask common Vietnamese phone numbers and email addresses in free text.
PHONE = re.compile(r'(?<!\d)(?:\+84|0084|0)(?:[ .-]?\d){9}(?!\d)')
EMAIL = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')

def mask_text(value):
    if value is None: return None
    if not isinstance(value, str): raise ValueError('review message is not text')
    return EMAIL.sub('[EMAIL]', PHONE.sub('[PHONE]', value))

def as_dict(value):
    if not isinstance(value, dict): raise ValueError('expected object')
    return value

def as_id(value):
    if isinstance(value, (str,int)) and not isinstance(value,bool) and str(value).isdigit() and int(value)>0: return str(value)
    raise ValueError('missing or invalid id')

def scalar(value):
    if value is None or isinstance(value,(str,int,float,bool)): return value
    raise ValueError('unexpected non-scalar field')

def normalize_body(body, kind, event_type):
    """Return a minimal normalized dict. Empty successful review pages remain valid."""
    body=as_dict(body)
    if event_type=='request':
        if kind=='detail': return {}
        if kind!='reviews': raise ValueError('unknown event kind')
        out={k:scalar(body[k]) for k in ('merchant_id','page_num','page_size') if k in body}
        if 'merchant_id' in out: out['merchant_id']=as_id(out['merchant_id'])
        return out
    if event_type!='response': raise ValueError('unknown event type')
    if kind=='detail':
        if body.get('error')!=0: raise ValueError('detail API returned an error')
        s=as_dict(as_dict(body.get('data')).get('store'))
        loc=as_dict(s.get('location') or {}); rating=as_dict(s.get('rating') or {})
        ids=s.get('main_category_ids') or []
        if not isinstance(ids,list): raise ValueError('unexpected category_ids')
        row={'restaurant_id':as_id(s.get('restaurant_id') or s.get('id')),'name':scalar(s.get('name')),
             **{k:scalar(loc.get(k)) for k in ('address','district','district_id','city','city_id','latitude','longitude')},
             'cuisine_type':None,'category_ids':[scalar(i) for i in ids], 'rating':scalar(rating.get('rating_score')),'review_count':scalar(rating.get('rating_total'))}
        if not isinstance(row['name'],str) or not row['name'].strip(): raise ValueError('missing restaurant name')
        return row
    if kind=='reviews':
        if body.get('code')!=0: raise ValueError('reviews API returned an error')
        data=as_dict(body.get('data')); items=data.get('user_feedbacks')
        if not isinstance(items,list): raise ValueError('missing user_feedbacks array')
        rows=[]
        for item in items:
            item=as_dict(item)
            row={'review_id':as_id(item.get('id')), 'restaurant_id':as_id(item['merchant_id']) if item.get('merchant_id') else None,
                 'review_text':mask_text(item.get('message')), 'rating':scalar(item.get('merchant_rate')), 'review_time':scalar(item.get('create_time'))}
            rows.append(row)
        return {'reviews':rows,'has_more':scalar(data.get('has_more')),'total':scalar(data.get('total'))}
    raise ValueError('unknown event kind')

def save_csv(path, rows, fields):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for row in rows:
            flat={k:row.get(k) for k in fields}
            if isinstance(flat.get('category_ids'),list): flat['category_ids']=json.dumps(flat['category_ids'],ensure_ascii=False)
            w.writerow(flat)
    tmp.replace(path)

def export_processed(events_dir, excluded_restaurant_ids=(), review_request_ids=None,
                     max_reviews_per_restaurant=None):
    """Rebuild CSV from normalized event files, deduplicated within this run."""
    events_dir=Path(events_dir); out=events_dir.parent/'processed'; out.mkdir(parents=True,exist_ok=True)
    requests={}; responses=[]; bad=0
    for p in sorted(events_dir.glob('*.json')):
        try:
            e=json.loads(p.read_text(encoding='utf-8')); key=(e['kind'],e['id'])
            if e['event']=='request': requests[key]=e
            elif e['event']=='response': responses.append((p,e,key))
        except (OSError,ValueError,TypeError,KeyError): bad+=1
    restaurants={}; reviews={}; pages=0; observations=0; skipped=0
    review_counts = Counter()
    observed_review_ids = set()
    for p,e,key in sorted(responses,key=lambda x:x[1].get('received_at','')):
        request=requests.get(key)
        if request is None or e.get('body_state')!='projected' or e.get('status')!=200:
            skipped+=1; continue
        b=e.get('body') or {}; rq=request.get('body') or {}; meta={'collected_at':request.get('received_at') or e.get('received_at'),'source_file':p.name}
        try:
            if e['kind']=='detail':
                rid=as_id(b.get('restaurant_id'))
                if rid in excluded_restaurant_ids: continue
                match=re.fullmatch(r'/api/v1/sdp/(\d+)/detail',request.get('path',''))
                if not match or match.group(1)!=rid: raise ValueError('detail id mismatch')
                restaurants[rid]={**b,**meta}
            elif e['kind']=='reviews':
                if review_request_ids is not None and e['id'] not in review_request_ids: continue
                if 'reviews' not in b or not isinstance(b['reviews'],list): raise ValueError('not normalized reviews')
                expected=as_id(rq['merchant_id']) if rq.get('merchant_id') else None
                if expected is not None and expected in excluded_restaurant_ids: continue
                batch=[]
                for row in b['reviews']:
                    rid=as_id(row.get('restaurant_id') or expected); review_id=as_id(row.get('review_id'))
                    if expected is not None and rid!=expected: raise ValueError('review merchant mismatch')
                    if rid in excluded_restaurant_ids: continue
                    batch.append(((rid,review_id),{**row,'restaurant_id':rid,**meta,'source_page':rq.get('page_num')}))
                for k,row in batch:
                    observed_review_ids.add(k)
                    if k not in reviews:
                        if max_reviews_per_restaurant is not None and review_counts[k[0]] >= max_reviews_per_restaurant:
                            continue
                        review_counts[k[0]] += 1
                    reviews[k]=row
                pages+=1; observations+=len(batch)
        except (ValueError,TypeError,KeyError): skipped+=1
    save_csv(out/'restaurants.csv', (restaurants[k] for k in sorted(restaurants)),RESTAURANT_FIELDS)
    save_csv(out/'reviews.csv',(reviews[k] for k in sorted(reviews)),REVIEW_FIELDS)
    stats={'unique_restaurants':len(restaurants),'unique_reviews':len(reviews),'review_pages':pages,'review_observations':observations,'duplicate_review_observations':observations-len(observed_review_ids),'reviews_without_restaurant_metadata':sum(k[0] not in restaurants for k in reviews),'reviews_with_empty_text':sum(not (r.get('review_text') or '').strip() for r in reviews.values()),'reviews_without_source_page':sum(r.get('source_page') is None for r in reviews.values()),'skipped_responses':skipped,'unreadable_events':bad}
    (out/'stats.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    print('[EXPORT]',json.dumps(stats,ensure_ascii=False),flush=True)
    return stats

def main():
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('events_dir',type=Path); args=p.parse_args()
    if not args.events_dir.is_dir(): p.error('events_dir does not exist')
    export_processed(args.events_dir)


if __name__ == '__main__':
    main()
