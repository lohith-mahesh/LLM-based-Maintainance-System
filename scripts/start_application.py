"""Serve the built frontend and FastAPI locally, without Docker."""
from pathlib import Path
import argparse,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if not (ROOT/'web/dist/index.html').is_file():
    raise SystemExit('Build the frontend first: npm --prefix web ci && npm --prefix web run build')
parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8000)
args=parser.parse_args()
import uvicorn
uvicorn.run('application.main:app',host='127.0.0.1',port=args.port)
