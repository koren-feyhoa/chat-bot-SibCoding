"""Run the REST API under a WSGI server rather than Flask's development server."""

import os

from waitress import serve

from api import app

if __name__ == "__main__":
    # Container must accept traffic from its network; Compose publishes only on localhost.
    container_host = "0.0.0.0"  # nosec B104
    serve(app, host=container_host, port=int(os.environ.get("APP_PORT", "8000")), threads=4)
