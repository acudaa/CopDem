#!/usr/bin/env python3
"""End-to-end Serbia pipeline. See run_enr54.py for the steps.

    python pipeline/run_serbia.py            # all steps
    python pipeline/run_serbia.py extract    # from a given step onward
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_enr54

if __name__ == "__main__":
    run_enr54.SERBIA.main(sys.argv)
