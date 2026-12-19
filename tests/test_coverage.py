"""Line coverage of dagproof/ stays at 95 % or more (tools/line_coverage.py,
standard library `trace` only). It runs the whole default suite under trace,
about 2 minutes, so it is a slow test (DAGPROOF_SLOW=1)."""

import os
import subprocess
import sys
import unittest

from tests.helpers import ROOT

SLOW = os.environ.get("DAGPROOF_SLOW") == "1"
INSIDE = os.environ.get("DAGPROOF_COVERAGE_RUN") == "1"


@unittest.skipUnless(SLOW and not INSIDE, "slow: set DAGPROOF_SLOW=1")
class LineCoverage(unittest.TestCase):
    def test_at_least_95_percent(self):
        p = subprocess.run([sys.executable, os.path.join("tools", "line_coverage.py"), "--min", "95"],
                           capture_output=True, cwd=ROOT, timeout=1200)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace")[-2000:])


if __name__ == "__main__":
    unittest.main()
