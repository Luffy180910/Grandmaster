import sys

if len(sys.argv) > 1:
    from hexaram.app.cli import main
else:
    from hexaram.app.gui import main

raise SystemExit(main())
