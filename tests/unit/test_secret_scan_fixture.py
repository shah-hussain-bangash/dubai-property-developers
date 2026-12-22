"""The scanner probe must stay above entropy thresholds for every generated value."""

import math
import runpy
import string
from collections import Counter
from pathlib import Path

module = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "scripts/maintenance/check_secret_scan.py")
)


def test_probe_has_fixed_high_entropy_and_safe_assignment_characters():
    for _ in range(25):
        token = module["synthetic_token"]()
        counts = Counter(token)
        assert len(token) == 52
        assert set(token[::2]) == set(string.ascii_lowercase)
        assert Counter(token[1::2]) == Counter((string.digits * 3)[:26])
        entropy = -sum((n / len(token)) * math.log2(n / len(token)) for n in counts.values())
        assert entropy > 4.9
