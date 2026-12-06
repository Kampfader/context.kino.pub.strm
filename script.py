# -*- coding: utf-8 -*-
import sys

from strmsync import app

action = sys.argv[1] if len(sys.argv) > 1 else ""
if action == "sync":
    app.sync_all("manual")
elif action == "manage":
    app.manage()
elif action == "browse":
    app.browse()
elif action == "setdir":
    app.choose_output_dir()
else:
    app.main_menu()
