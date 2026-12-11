"""Lance MeetScribe : python app.py  →  http://127.0.0.1:8030"""
import os
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import uvicorn  # noqa: E402

HOST, PORT = "127.0.0.1", int(os.environ.get("MEETSCRIBE_PORT", 8030))

if __name__ == "__main__":
    if "--no-browser" not in sys.argv:
        threading.Timer(2.0, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    uvicorn.run("meetscribe.api:app", host=HOST, port=PORT, log_level="info")
