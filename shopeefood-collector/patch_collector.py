"""Patch only the known Collector MVP integration points. No network calls."""
import argparse
import ast
import re
from pathlib import Path

p=argparse.ArgumentParser(); p.add_argument('file',nargs='?',default='collector_mvp.py',type=Path); args=p.parse_args()
path=args.file
src=path.read_text(encoding='utf-8-sig')
if 'from collector_parser import normalize_body, export_processed' in src:
    raise SystemExit('Already patched. No changes made.')
if not (path.parent/'collector_parser.py').is_file(): raise SystemExit('Put collector_parser.py beside collector_mvp.py first.')
tree=ast.parse(src)
classes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Capture']
main=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main']
if len(classes)!=1 or len(main)!=1: raise SystemExit('Unexpected Collector version. No changes made.')
accept=[n for n in classes[0].body if isinstance(n,ast.FunctionDef) and n.name=='accept']
if len(accept)!=1: raise SystemExit('Cannot identify Capture.accept. No changes made.')
lines=src.splitlines(keepends=True)
a=accept[0]; segment=''.join(lines[a.lineno-1:a.end_lineno]); replacement,count=re.subn(r'\bproject\(\s*body\s*,\s*kind\s*\)', 'normalize_body(body, kind, et)',segment)
if count!=1 or not re.search(r'\bet\b',segment) or 'decode_body' not in segment: raise SystemExit('Capture.accept differs from expected code. No changes made.')
# Ensure the current code uses the same event directory and main cleanup structure.
if not any(isinstance(n,ast.Attribute) and n.attr=='dir' and isinstance(n.value,ast.Name) and n.value.id=='self' for n in ast.walk(classes[0])): raise SystemExit('Capture.dir not found. No changes made.')
tries=[n for n in main[0].body if isinstance(n,ast.Try) and n.finalbody]
if len(tries)!=1 or not any(isinstance(n,ast.Name) and n.id=='capture' for n in ast.walk(main[0])): raise SystemExit('main cleanup differs. No changes made.')
last=tries[0].finalbody[-1]; indent=' '*last.col_offset
# Insert after receiver cleanup so files already captured are exported even on a stop.
insert=last.end_lineno
lines[insert:insert]=[f'\n{indent}try:\n{indent}    if not args.ui_only:\n{indent}        export_processed(capture.dir)\n{indent}except Exception as export_error:\n{indent}    print("[EXPORT ERROR]", type(export_error).__name__, flush=True)\n']
lines[a.lineno-1:a.end_lineno]=[replacement]
new=''.join(lines)
# Put import after module docstring and any future imports.
t=ast.parse(new); i=0
for idx,n in enumerate(t.body):
    if (idx==0 and isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)) or (isinstance(n,ast.ImportFrom) and n.module=='__future__'): i=n.end_lineno
    else: break
ls=new.splitlines(keepends=True); ls[i:i]=['\nfrom collector_parser import normalize_body, export_processed\n']; new=''.join(ls)
compile(new,str(path),'exec')
backup=path.with_name(path.name+'.bak')
if backup.exists(): raise SystemExit('Backup already exists. No changes made; preserve or rename backup first.')
backup.write_bytes(path.read_bytes()); tmp=path.with_suffix('.patch.tmp'); tmp.write_text(new,encoding='utf-8'); tmp.replace(path)
print('Patched:',path,'| Backup:',backup)
