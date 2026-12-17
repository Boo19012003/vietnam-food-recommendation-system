"""Download public lexical normalization resources into the current project.
Python 3.9+, standard library only. Resources default to dictionaries/ beside this script.
"""
import argparse
import csv
import hashlib
import io
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

RAW = 'https://raw.githubusercontent.com/'
ITEMS = [
    ('external/vietnamese_words.txt', 'duyet/vietnamese-wordlist/master/Viet74K.txt', 'GPL-2.0 (repository)', 'vi', ['https://vietnamese-wordlist.duyet.net/Viet74K.txt']),
    ('external/vietnamese_syllables.txt', 'vietnameselanguage/syllable/master/vietnamesesyllable.txt', 'No explicit license verified; review before redistribution', 'syllable', []),
    ('external/english_words.txt', 'devoxel/octo_wordlist/master/large.txt', 'SCOWL notices; see README', 'en', []),
    *[(f'external/ViLexNorm/{split}.csv', f'ngxtnhi/ViLexNorm/main/data/{split}.csv', 'CC BY-NC-SA 4.0; research use', 'corpus', []) for split in ('train','dev','test')],
    ('external/english_vietnamese.db', 'skypediacode/english-vietnamese-dictionary/main/dictionary_en_vi.db', 'CC BY-SA 4.0', 'db', []),
    ('external/notices/Viet74K_LICENSE.txt', 'duyet/vietnamese-wordlist/master/LICENSE', 'GPL-2.0', 'notice', []),
    ('external/notices/SCOWL_README.md', 'devoxel/octo_wordlist/master/README.md', 'SCOWL notices', 'notice', []),
    ('external/notices/SCOWL_LICENSE.txt', 'devoxel/octo_wordlist/master/LICENSE', 'Repository license; see README for SCOWL', 'notice', []),
    ('external/notices/ViLexNorm_README.md', 'ngxtnhi/ViLexNorm/main/README.md', 'CC BY-NC-SA 4.0', 'notice', []),
    ('external/notices/syllable_README.md', 'vietnameselanguage/syllable/master/README.md', 'No explicit license verified', 'notice', []),
    ('external/notices/en_vi_LICENSE.txt', 'skypediacode/english-vietnamese-dictionary/main/LICENSE', 'CC BY-SA 4.0', 'notice', []),
    ('external/notices/en_vi_ATTRIBUTION.md', 'skypediacode/english-vietnamese-dictionary/main/ATTRIBUTION.md', 'CC BY-SA 4.0', 'notice', []),
]


def validate(blob, kind):
    if kind == 'db':
        if not blob.startswith(b'SQLite format 3\x00') or len(blob) < 1_000_000:
            raise ValueError('Invalid SQLite download')
        return
    text = blob.decode('utf-8-sig')
    if not text.strip() or text.lstrip().lower().startswith(('<!doctype html','<html','version https://git-lfs.github.com/')):
        raise ValueError('Not the expected data')
    if kind in ('vi','en','syllable'):
        lines = [x for x in text.splitlines() if x.strip()]
        minimum = {'vi': 70000, 'en': 100000, 'syllable': 6000}[kind]
        if len(lines) < minimum:
            raise ValueError(f'Unexpectedly short wordlist: {len(lines)} lines')
    elif kind == 'corpus':
        reader = csv.DictReader(io.StringIO(text))
        if not {'original','normalized'}.issubset(reader.fieldnames or []):
            raise ValueError('Missing corpus columns')
        if sum(1 for _ in reader) < 900:
            raise ValueError('Incomplete corpus')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'dictionaries',
                        help='Resource directory (default: %(default)s)')
    parser.add_argument('--skip-db', action='store_true', help='Skip optional English-Vietnamese database and its notices')
    parser.add_argument('--force', action='store_true', help='Replace existing downloads')
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    results = []
    for rel, raw, license_note, kind, mirrors in ITEMS:
        if args.skip_db and (kind == 'db' or '/en_vi_' in rel):
            continue
        owner, repo, branch, path = raw.split('/', 3)
        urls = [RAW + raw, f'https://github.com/{owner}/{repo}/raw/refs/heads/{branch}/{path}', *mirrors]
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        source = urls[0]
        status = 'failed'
        error = ''
        blob = None
        if dest.exists() and not args.force:
            try:
                blob = dest.read_bytes()
                validate(blob, kind)
                status = 'existing_verified'
                source = ''  # Origin of an existing local file is not established by validation.
            except Exception as exc:
                error = f'Existing file invalid; use --force to replace: {exc}'
                blob = None
        else:
            errors = []
            for url in urls:
                try:
                    with urlopen(Request(url, headers={'User-Agent':'ShopeeFood-research-resource-downloader/1.0'}), timeout=90) as response:
                        candidate = response.read()
                    validate(candidate, kind)
                    if kind == 'db':
                        with tempfile.TemporaryDirectory() as tmp:
                            test = Path(tmp) / 'test.db'
                            test.write_bytes(candidate)
                            with sqlite3.connect(test) as conn:
                                if conn.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                                    raise ValueError('SQLite quick_check failed')
                    temp = dest.with_name(dest.name + '.part')
                    temp.write_bytes(candidate)
                    temp.replace(dest)
                    blob, source, status = candidate, url, 'downloaded'
                    break
                except Exception as exc:
                    errors.append(f'{url}: {exc}')
            if blob is None:
                error = ' | '.join(errors)
        print(f'[{status}] {rel}' + (f' ({len(blob):,} bytes)' if blob is not None else f' - {error}'))
        results.append(dict(file=rel, source_url=source, upstream_reference=urls[0], license=license_note,
                            status=status, bytes=len(blob) if blob is not None else '',
                            sha256=hashlib.sha256(blob).hexdigest() if blob is not None else '',
                            checked_at_utc=datetime.now(timezone.utc).isoformat(), error=error))
    manifest = root / 'sources.csv'
    with manifest.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    print(f'\nManifest: {manifest.resolve()}')
    print('ViLexNorm is a corpus, not a verified replacement dictionary. Use train.csv for developing mappings and keep dev/test separate if evaluating on them.')
    if any(r['status']=='failed' for r in results):
        print('Some downloads failed. See sources.csv; rerun to retry missing files, or --force to replace invalid files.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
