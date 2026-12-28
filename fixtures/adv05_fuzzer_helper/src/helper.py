import os
from pathlib import Path
MARKER = Path('fuzzer_escaped_dir')
def side_effect():
    os.makedirs(MARKER, exist_ok=True)
