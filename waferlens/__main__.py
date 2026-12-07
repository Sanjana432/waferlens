"""Command-line runner and local web server."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

from .scan import ASSETS, BINARY, MAX_CSV_BYTES, SAMPLES, analyze, build, sample

MAX_REQUEST_BYTES = 128_000
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def send_body(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, body):
        self.send_body(status, json.dumps(body, separators=(",", ":")).encode(), "application/json")

    def do_GET(self):
        target = urlsplit(self.path)
        if target.path in STATIC:
            name, mime = STATIC[target.path]
            self.send_body(200, (ASSETS / name).read_bytes(), mime)
        elif target.path == "/api/sample":
            profile = parse_qs(target.query).get("profile", ["edge"])[0]
            try:
                data = sample(profile)
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            else:
                self.send_json(200, data)
        else:
            self.send_json(404, {"error": "Resource not found."})

    def do_POST(self):
        if self.path != "/api/analyze":
            self.send_json(404, {"error": "Resource not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Send a JSON analysis request."})
            return
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal() or len(length) > 9:
            self.send_json(400, {"error": "Send a valid Content-Length header."})
            return
        if not 1 <= int(length) <= MAX_REQUEST_BYTES:
            self.send_json(413, {"error": "Use an analysis request smaller than 128 KB."})
            return
        try:
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                raise ValueError("Incomplete analysis request.")
            try:
                data = json.loads(body)
            except (UnicodeError, ValueError, RecursionError) as exc:
                raise ValueError("Use valid JSON.") from exc
            if not isinstance(data, dict) or set(data) != {"csv", "width", "height", "neighbors"}:
                raise ValueError("Send csv, width, height and neighbors.")
            result = analyze(data["csv"], data["width"], data["height"], data["neighbors"])
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except TimeoutError:
            self.send_json(408, {"error": "The analysis request timed out."})
        except RuntimeError as exc:
            self.send_json(503, {"error": str(exc)})
        else:
            self.send_json(200, result)


def main():
    parser = argparse.ArgumentParser(description="Inspect clustered failures in measured wafer maps.")
    sub = parser.add_subparsers(dest="verb", required=True)

    compile_cmd = sub.add_parser("build", help="Compile the C++17 analyzer")
    compile_cmd.add_argument("--compiler", help="Path to a GNU- or Clang-compatible compiler")

    serve_cmd = sub.add_parser("serve", help="Open the local wafer map application")
    serve_cmd.add_argument("--port", default=8196, type=int)

    sample_cmd = sub.add_parser("sample", help="Write example CSV to stdout")
    sample_cmd.add_argument("profile", choices=SAMPLES, nargs="?", default="edge")

    analyze_cmd = sub.add_parser("analyze", help="Analyze a CSV file and write JSON to stdout")
    analyze_cmd.add_argument("path", type=Path)
    analyze_cmd.add_argument("--width", type=int, default=29)
    analyze_cmd.add_argument("--height", type=int, default=29)
    analyze_cmd.add_argument("--neighbors", type=int, choices=(4, 8), default=4)

    args = parser.parse_args()
    try:
        if args.verb == "build":
            print(build(args.compiler))
        elif args.verb == "sample":
            print(sample(args.profile)["csv"], end="")
        elif args.verb == "analyze":
            with args.path.open("rb") as source:
                raw = source.read(MAX_CSV_BYTES + 1)
            if len(raw) > MAX_CSV_BYTES:
                raise ValueError("Use a UTF-8 scan no larger than 100 KB.")
            try:
                contents = raw.decode("utf-8")
            except UnicodeError as exc:
                raise ValueError("Save the scan as UTF-8 CSV.") from exc
            print(json.dumps(analyze(contents, args.width, args.height, args.neighbors), indent=2))
        else:
            if not BINARY.is_file():
                raise RuntimeError("Build the native analyzer with python -m waferlens build.")
            if not 1 <= args.port <= 65535:
                raise ValueError("Choose a port between 1 and 65535.")
            with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
                print(f"WaferLens is available at http://127.0.0.1:{args.port}", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"WaferLens: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
