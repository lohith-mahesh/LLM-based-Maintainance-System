from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from documentation_tools.retrieval import build_index

if __name__ == '__main__':
    print(f'Indexed {build_index()} document section revisions')
