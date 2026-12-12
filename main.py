"""Sijil launcher.

Thin wrapper so the app can be started with `python main.py` as well as
`python -m sijil` or the installed `sijil` command.

    python main.py                # desktop window
    python main.py --no-window    # server only, open the printed URL in a browser
    python main.py --debug        # window with devtools
"""

import sys

from sijil.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
