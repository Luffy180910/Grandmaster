import sys

if len(sys.argv) > 1:
    from grandmaster.app.cli import main
else:
    from grandmaster.app.gui import main

raise SystemExit(main())
