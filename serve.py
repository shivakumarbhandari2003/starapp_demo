"""
STARAPP LOCAL FULL-STACK LAUNCHER
Launches the FastAPI backend with persistent SQLite3 storage, REST APIs,
server-side RBAC, and static frontend presentation serving.
"""

import sys
import os

DIRECTORY = os.path.dirname(os.path.abspath(__file__))
if DIRECTORY not in sys.path:
    sys.path.insert(0, DIRECTORY)

try:
    import uvicorn
    HAVE_UVICORN = True
except ImportError:
    HAVE_UVICORN = False


def _option(name, default=""):
    """--name VALUE or --name=VALUE from the command line."""
    for i, a in enumerate(sys.argv[1:], 1):
        if a == name and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def main():
    # python serve.py --today 2027-07-14 [--port 8001]
    # --today pins the app's "today" (IST): the demo cycle starts in the future of the machine's date, so without it every day after the cycle's first day is locked.
    today = _option("--today")
    if today:
        os.environ["STARAPP_FAKE_TODAY"] = today
    port = int(_option("--port", "8000") or 8000)
    if HAVE_UVICORN:
        print("==================================================================")
        print("   STARAPP FULL-STACK PLATFORM — LOCAL PRODUCTION SERVER")
        print("==================================================================")
        print(" * Architecture: Modular FastAPI + SQLite3 + Native Frontend")
        print(f" * Local URL:    http://127.0.0.1:{port}")
        print(f" * API Docs:     http://127.0.0.1:{port}/docs")
        print(f" * Health Check: http://127.0.0.1:{port}/api/health")
        if today:
            print(f" * Today is pinned to {today} (STARAPP_FAKE_TODAY): the app behaves as if it were that day")
        print("==================================================================")
        uvicorn.run(
            "backend.app.main:app",
            host="127.0.0.1",
            port=port,
            reload=True,
            reload_dirs=[DIRECTORY],
        )
    else:
        print("[WARN] uvicorn not installed. Falling back to static http.server...")
        import http.server
        import socketserver
        socketserver.TCPServer.allow_reuse_address = True
        handler = http.server.SimpleHTTPRequestHandler
        try:
            with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
                print(f"Serving static StarApp at http://127.0.0.1:{port} (Ctrl+C to stop)...")
                httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStarApp server stopped gracefully.")


if __name__ == "__main__":
    main()
