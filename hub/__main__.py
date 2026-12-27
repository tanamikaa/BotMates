"""Start the hub: python -m hub --port 8000 --data data"""
import argparse
import os
import secrets
from pathlib import Path

import uvicorn

from hub.app import create_app
from hub.db import Database

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=8000)
parser.add_argument("--data", type=Path, default=Path("data"))
options = parser.parse_args()

options.data.mkdir(parents=True, exist_ok=True)
token = os.environ.get("BOTMATES_HUMAN_TOKEN") or secrets.token_urlsafe(24)
app = create_app(Database(str(options.data / "hub.db")), token)
uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")
