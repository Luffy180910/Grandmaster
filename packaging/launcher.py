"""PyInstaller 入口。"""

import sys

from hexaram.app import main

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        from hexaram.app import selftest

        raise SystemExit(selftest(sys.argv[2] if len(sys.argv) > 2 else None))
    if len(sys.argv) > 1 and sys.argv[1] not in ("--gui",):
        from hexaram.cli import main as cli_main

        raise SystemExit(cli_main(sys.argv[1:]))
    raise SystemExit(main())
