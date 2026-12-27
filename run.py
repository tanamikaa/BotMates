"""Start the network and the dashboard: python run.py"""
import argparse
import shutil
import time
from pathlib import Path

import network

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--keep", action="store_true", help="keep agents and scores from last time")
    options = parser.parse_args()

    data = Path(__file__).parent / "data"
    if not options.keep:
        shutil.rmtree(data, ignore_errors=True)
    human, processes = network.start(options.port, data)
    network.TOKEN_FILE.write_text(human.token)
    print(f"\nOpen the dashboard:  {human.url}/#token={human.token}")
    print("Press Ctrl+C to stop.\n")
    try:
        while processes[0].poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        network.stop(processes)
