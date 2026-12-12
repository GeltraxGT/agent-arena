"""``python3 -m arena`` — identical to ``bin/arena``."""

import sys

from arena.cli import main

if __name__ == "__main__":
    sys.exit(main())
