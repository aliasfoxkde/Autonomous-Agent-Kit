#!/usr/bin/env python3
"""Usage: python aak.py init NAME | run [--assume] | status | retry T-001 | doctor | install | gates"""
import sys

if sys.version_info < (3, 11):
    sys.exit("Python 3.11 or newer is required.")

from aak.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())