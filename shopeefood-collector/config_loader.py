"""Strict YAML configuration for a single authorized collection task."""
from pathlib import Path

# Only settings actually implemented by the collector are accepted.
SECTIONS = {
    'project': {'output_dir': 'output_dir'},
    'emulator': {'avd': 'avd', 'serial': 'serial', 'toolkit_exe': 'toolkit_exe'},
    'collection': {'categories': 'categories', 'category': 'category', 'restaurants_per_task': 'restaurants', 'max_reviews': 'max_reviews'},
    'pagination': {'max_review_swipes': 'max_swipes', 'review_idle_limit': 'idle_limit', 'max_list_swipes': 'max_list_swipes', 'list_idle_limit': 'list_idle_limit'},
    'storage': {'database': 'dataset_db', 'export_dir': 'dataset_export_dir'},
}
PATHS = {'output_dir', 'toolkit_exe', 'dataset_db', 'dataset_export_dir'}
INTS = {'restaurants','max_reviews','max_swipes','idle_limit','max_list_swipes','list_idle_limit'}

def read_yaml(path):
    try:
        import yaml
    except ImportError as exc:
        raise ValueError('Install PyYAML: python -m pip install PyYAML') from exc
    class UniqueLoader(yaml.SafeLoader):
        pass
    def mapping(loader, node):
        result = {}
        for k, v in node.value:
            key = loader.construct_object(k)
            if not isinstance(key, str) or key in result:
                raise ValueError('YAML keys must be unique strings')
            result[key] = loader.construct_object(v)
        return result
    UniqueLoader.add_constructor('tag:yaml.org,2002:map', mapping)
    path = Path(path).resolve()
    try:
        obj = yaml.load(path.read_text(encoding='utf-8-sig'), Loader=UniqueLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f'Cannot read config: {exc}') from exc
    return obj


def _load(path, batch=False):
    path = Path(path).resolve()
    obj = read_yaml(path)
    if not isinstance(obj, dict): raise ValueError('Invalid YAML sections')
    location = obj.pop('location', None)
    if set(obj)-set(SECTIONS):
        raise ValueError('Invalid YAML sections')
    out = {}
    if isinstance(obj.get('collection'), dict) and {'category', 'categories'}.issubset(obj['collection']):
        raise ValueError('Use collection.category or collection.categories, not both')
    for section, values in obj.items():
        if not isinstance(values,dict) or set(values)-set(SECTIONS[section]):
            raise ValueError(f'Invalid keys in {section}')
        for key, val in values.items():
            dest = SECTIONS[section][key]
            if dest == 'categories':
                import unicodedata
                if not isinstance(val, list) or not val or any(not isinstance(x, str) or not x.strip() for x in val):
                    raise ValueError('collection.categories must be a nonempty list of labels')
                val = [unicodedata.normalize('NFC', x.strip()) for x in val]
                if len({x.casefold() for x in val}) != len(val):
                    raise ValueError('Duplicate category labels')
            elif dest in INTS:
                if type(val) is not int or val <= 0: raise ValueError(f'{section}.{key} must be a positive integer')
            elif val is None and dest in {'avd','toolkit_exe','dataset_db','dataset_export_dir'}:
                pass
            elif not isinstance(val,str) or not val.strip():
                raise ValueError(f'{section}.{key} must be a nonempty string')
            elif dest in PATHS:
                val = str((path.parent / val).resolve())
            out[dest] = val
    categories = out.pop('categories', None)
    if batch:
        out['categories'] = categories or [out.pop('category', 'Trà Sữa')]
    elif categories is not None:
        if len(categories) != 1:
            raise ValueError('Multiple categories: use task_manager.py --config CONFIG')
        out['category'] = categories[0]
    if location is not None:
        from location_config import load_locations
        loc_options=load_locations(location, path.parent, read_yaml)
        if loc_options and not batch: raise ValueError('Location configuration requires task_manager.py')
        out.update(loc_options)
    return out


def load_config(path):
    return _load(path)


def load_batch_config(path):
    return _load(path, batch=True)
