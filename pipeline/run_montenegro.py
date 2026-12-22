#!/usr/bin/env python3
"""End-to-end Montenegro pipeline. See run_enr54.py for the steps.

    python pipeline/run_montenegro.py            # all steps
    python pipeline/run_montenegro.py extract    # from a given step onward

Note: the qgis step regenerates copdem_montenegro.qgs; edits made to it in
QGIS since the last commit are overwritten (git keeps the previous version).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_enr54

if __name__ == "__main__":
    run_enr54.MONTENEGRO.main(sys.argv)
