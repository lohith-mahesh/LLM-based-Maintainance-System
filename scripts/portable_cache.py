"""Export/import a small compatible synthetic investigation cache as JSON."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from application.cache_portability import build_bundle,import_bundle

p=argparse.ArgumentParser();p.add_argument('action',choices=['export','import']);p.add_argument('path',type=Path);p.add_argument('--include-messages',action='store_true');args=p.parse_args()
if args.action=='export':
    bundle=build_bundle(include_messages=args.include_messages)
    if not bundle['investigations']:raise SystemExit('No compatible completed investigations to export.')
    with args.path.open('x',encoding='utf-8') as f:json.dump(bundle,f,ensure_ascii=False,indent=2,allow_nan=False)
    print('Exported',len(bundle['investigations']),'compatible records to',args.path)
else:
    if args.path.stat().st_size>32*1024*1024:raise SystemExit('Cache bundle exceeds 32 MiB.')
    with args.path.open(encoding='utf-8') as f:bundle=json.load(f)
    print('Validated and imported',import_bundle(bundle),'compatible records')
