import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    not (ROOT / "onnx_model" / "text_model.onnx").exists()
    or not (ROOT / "search_snapshot" / "index.npz").exists(),
    reason="needs the local onnx_model/ and search_snapshot/ folders",
)


def test_search_results_match_golden_master():
    done = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "golden_search.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
