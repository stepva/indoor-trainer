"""PyInstaller entry point (the package itself can't be the script)."""

import sys
from pathlib import Path

if len(sys.argv) == 3 and sys.argv[1] == "--self-check":
    from trainer.selfcheck import main as self_check

    sys.exit(self_check(Path(sys.argv[2])))

from trainer.app import main

main()
