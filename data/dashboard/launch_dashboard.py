import os
import sys
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler

PORT = 8055

class CustomHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        """Serve files relative to the dashboard directory using the standard HTTP handler.

        :param args: Positional arguments forwarded by the HTTP server.
        :param kwargs: Additional handler keyword arguments.
        """
        super().__init__(*args, directory=os.path.dirname(os.path.abspath(__file__)), **kwargs)

def main():
    """Open the dashboard on a loopback HTTP server and serve its static files until interrupted. The
    browser opens automatically when available.
    """
    server_address = ('127.0.0.1', PORT)
    httpd = HTTPServer(server_address, CustomHandler)
    url = f"http://localhost:{PORT}/index.html"
    print("=" * 60)
    print("  Signova Data Engineering Hub & EDA Dashboard")
    print(f"  Running locally at: {url}")
    print("  Press Ctrl+C to stop the dashboard server.")
    print("=" * 60)
    try:
        webbrowser.open(url)
    except Exception as e:
        print(f"Could not open browser automatically: {e}")
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping dashboard server...")
        httpd.server_close()

if __name__ == "__main__":
    main()
