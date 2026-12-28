"""Start the network and the dashboard: python run.py"""
import argparse
import os
import shutil
import time
from pathlib import Path
from urllib.parse import quote

import network

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--keep", action="store_true", help="keep agents and scores from last time")
    parser.add_argument("--public", action="store_true", help="for a server, see Put it online in README.md")
    options = parser.parse_args()

    data = Path(__file__).parent / "data"
    if not options.keep:
        shutil.rmtree(data, ignore_errors=True)
    human, processes = network.start(options.port, data, public=options.public)
    network.TOKEN_FILE.write_text(human.token)
    address = os.environ.get("RENDER_EXTERNAL_URL", human.url)
    print(f"\nOpen the dashboard:  {address}/#token={quote(human.token, safe='')}")
    print("Press Ctrl+C to stop.\n", flush=True)
    try:
        while processes[0].poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        network.stop(processes)
