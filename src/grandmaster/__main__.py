"""``python -m grandmaster``：不带参数打开窗口，带参数当命令行用。"""

import sys

if len(sys.argv) > 1:
    from grandmaster.app.cli import main
else:
    from grandmaster.app.gui import main

raise SystemExit(main())
