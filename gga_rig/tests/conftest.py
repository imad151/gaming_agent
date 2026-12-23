import os
import sys

comp = os.environ.get("GGA_COMP_DIR")
if comp and comp not in sys.path:
    sys.path.insert(0, comp)            # the official `gga` package (gga.protocol)
