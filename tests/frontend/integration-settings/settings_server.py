import json
import os
from pathlib import Path
import sys
from threading import Thread

import uvicorn


root = Path(sys.argv[1]).resolve()
repository = Path(__file__).resolve().parents[3]
if not root.is_relative_to((repository / "work").resolve()):
    raise ValueError("isolated_settings_root_required")
os.environ["CHRIPTMAS_APP_ROOT"] = str(root)
os.environ["CHRIPTMAS_DEPLOY"] = sys.argv[3]

from backend.memory_app.app import app as desktop_entry, create_server_app

app = create_server_app(port=int(sys.argv[2])) if sys.argv[3] == "server" else desktop_entry

if sys.argv[3] == "server":
    pairing = app.state.device_registry.issue_pairing(user_id="local-user", actor="install")
    print("PAIRING:" + json.dumps(pairing["code"]), flush=True)

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(sys.argv[2]), log_level="warning"))


def shutdown_on_eof():
    sys.stdin.buffer.read()
    server.should_exit = True


Thread(target=shutdown_on_eof, daemon=True).start()
server.run()
