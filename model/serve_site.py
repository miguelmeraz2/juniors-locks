"""v0.21.6 local web server for Junior's Locks (used by serve.command).

Same as `python3 -m http.server 8765 --bind 127.0.0.1`, plus `Cache-Control: no-cache`
so the browser re-checks each file and never shows stale pages, styles or scripts
after an upgrade. Serves only on this computer (127.0.0.1).
"""
import functools
import http.server
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()


def main():
    handler = functools.partial(Handler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(('127.0.0.1', PORT), handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
