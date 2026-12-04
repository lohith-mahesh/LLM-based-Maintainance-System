"""Prepare missing generated data without deleting or overwriting existing directories."""
import subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def run(script):
    print('Running',script,flush=True)
    subprocess.run([sys.executable,str(ROOT/'scripts'/script)],cwd=ROOT,check=True)

def main():
    fleet=ROOT/'data/processed/fleet_v1'; truth=ROOT/'evaluation/ground_truth/fleet_v1'
    if not fleet.exists():
        if truth.exists(): raise SystemExit('Evaluation fleet exists without operational fleet; move it aside explicitly before generation.')
        run('acquire.py');run('generate_fleet.py')
    elif not (fleet/'manifest.json').is_file(): raise SystemExit('Fleet directory is incomplete. Preserve it and move it aside explicitly before generating.')
    index=ROOT/'data/processed/documentation.sqlite'
    if not index.exists():run('build_document_index.py')
    else:
        sys.path.insert(0,str(ROOT))
        from documentation_tools.retrieval import DocumentationIndex
        try: DocumentationIndex()
        except ValueError: raise SystemExit('Documentation index is stale. Preserve or move it aside, then run python scripts/build_document_index.py.')
    diagnostics=ROOT/'data/processed/diagnostics_v1'
    if not diagnostics.exists():run('run_diagnostics.py')
    elif not (diagnostics/'manifest.json').is_file(): raise SystemExit('Diagnostic directory is incomplete. Preserve it and move it aside explicitly before generating.')
    sys.path.insert(0,str(ROOT))
    from application.main import readiness
    status=readiness()
    print('Data readiness:',status['data_ready'])
    for name,ok in status['checks'].items():print(' ',name, 'ready' if ok else 'MISSING')
    if not status['data_ready']:raise SystemExit('Preparation incomplete; restore missing artifacts or follow README reproduction instructions.')
    print('Inference configured:',status['inference']['configured'])

if __name__=='__main__':main()
