"""Validate opted-in anchor config and freeze it into a batch manifest."""
import re
from pathlib import Path
from location_verifier import coords


def validate_anchor(anchor):
    if not isinstance(anchor,dict) or set(anchor)!={'id','name','latitude','longitude'}: raise ValueError('Invalid anchor fields')
    if not isinstance(anchor['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',anchor['id']): raise ValueError('Invalid location id')
    if not isinstance(anchor['name'],str) or not anchor['name'].strip(): raise ValueError('Invalid location name')
    return {**anchor,**coords(anchor['latitude'],anchor['longitude'])}


def load_locations(value, base, read_yaml):
    if not isinstance(value,dict) or set(value)-{'enabled','config_file','verification_tolerance_meters','verification_timeout','settle_seconds'}: raise ValueError('Invalid location settings')
    if type(value.get('enabled',False)) is not bool: raise ValueError('location.enabled must be boolean')
    if not value.get('enabled',False): return {}
    f=value.get('config_file')
    if not isinstance(f,str) or not f.strip(): raise ValueError('Missing location.config_file')
    obj=read_yaml(Path(base)/f)
    if not isinstance(obj,dict) or set(obj)!={'locations'} or not isinstance(obj['locations'],list): raise ValueError('Invalid locations file')
    anchors=[]; seen=set()
    for row in obj['locations']:
        if not isinstance(row,dict) or type(row.get('enabled',True)) is not bool: raise ValueError('Invalid location row')
        a=validate_anchor({k:v for k,v in row.items() if k!='enabled'})
        if a['id'] in seen: raise ValueError('Duplicate location id')
        seen.add(a['id'])
        if row.get('enabled',True): anchors.append(a)
    if not anchors: raise ValueError('No enabled locations')
    settings={k:value.get(k,d) for k,d in [('verification_tolerance_meters',100),('verification_timeout',30),('settle_seconds',5)]}
    validate_settings(settings)
    return {'locations':anchors,'location_settings':settings}


def validate_settings(value):
    if not isinstance(value,dict) or set(value)!={'verification_tolerance_meters','verification_timeout','settle_seconds'}: raise ValueError('Invalid saved location settings')
    for key,default,lo,hi in [('verification_tolerance_meters',100,1,500),('verification_timeout',30,5,90),('settle_seconds',5,5,30)]:
        v=value.get(key,default)
        if type(v) is not int or not lo<=v<=hi: raise ValueError(f'Invalid location.{key}')

