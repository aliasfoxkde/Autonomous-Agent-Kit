#!/usr/bin/env python3
"""Usage: python aak.py init NAME | run [--assume] | status | retry T-001 | doctor | install | gates"""

import sys

from aak.cli import main

if __name__ == "__main__":
    sys.exit(main())
