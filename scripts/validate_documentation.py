from pathlib import Path
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from documentation_tools.validation import validate

if __name__ == '__main__':
    result=validate()
    path=Path('evaluation/ground_truth/phase_02_documentation_validation.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
