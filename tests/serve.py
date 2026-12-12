import sys

import common  # noqa: F401
from waitress import create_server

from cliproom.server import app

if __name__ == "__main__":
    server = create_server(app, host="127.0.0.1", port=0, threads=3)
    print(server.effective_port, file=sys.stdout, flush=True)
    server.run()
