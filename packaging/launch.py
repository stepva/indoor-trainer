"""PyInstaller entry point (the package itself can't be the script)."""

import sys
from pathlib import Path

if len(sys.argv) == 3 and sys.argv[1] == "--self-check":
    from trainer.selfcheck import main as self_check

    sys.exit(self_check(Path(sys.argv[2])))

if len(sys.argv) == 4 and sys.argv[1] == "--self-update":
    from trainer.selfcheck import main as self_check

    sys.exit(self_check(Path(sys.argv[2]), update_url=sys.argv[3]))

if len(sys.argv) == 3 and sys.argv[1] == "--version-check":
    from trainer.updater import report_version

    report_version(Path(sys.argv[2]))
    sys.exit()

if len(sys.argv) == 4 and sys.argv[1] == "--finish-update":
    from trainer.updater import finish_update_main

    sys.exit(finish_update_main(sys.argv[2], sys.argv[3]))

from trainer.app import main

main()
