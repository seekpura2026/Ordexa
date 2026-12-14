"""Entry point for ``python3 -m ordexa``."""
import sys

from ordexa.cli import main

sys.exit(main(sys.argv[1:]))
