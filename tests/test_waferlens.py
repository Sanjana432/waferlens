from http import HTTPStatus
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from waferlens.__main__ import Handler
from waferlens.scan import BINARY, ROOT, analyze, sample


SMALL = "x,y,result\n0,0,fail\n1,1,fail\n4,0,fail\n2,2,pass\n"


class ScanTest(unittest.TestCase):
    def test_four_and_eight_neighbors(self):
        four = analyze(SMALL, 5, 5, 4)
        eight = analyze(SMALL, 5, 5, 8)
        self.assertEqual([cluster["sites"] for cluster in four["clusters"]], [[0], [4], [6]])
        self.assertEqual([cluster["sites"] for cluster in eight["clusters"]], [[0, 6], [4]])
        self.assertEqual(eight["clusters"][0]["bounds"], [0, 0, 1, 1])
        self.assertEqual(eight["clusters"][0]["edge_sites"], 1)
        self.assertEqual(eight["measured"], [0, 6, 4, 12])

    def test_order_is_independent_of_csv_order(self):
        original = analyze(SMALL, 5, 5, 4)
        header, *rows = SMALL.splitlines()
        reordered = analyze("\n".join([header, *reversed(rows)]), 5, 5, 4)
        self.assertEqual(reordered["clusters"], original["clusters"])
        self.assertEqual(set(reordered["measured"]), set(original["measured"]))

    def test_measured_die_counts_by_region(self):
        result = analyze(SMALL, 5, 5, 8)
        self.assertEqual((result["tested"], result["passed"], result["failed"]), (4, 1, 3))
        self.assertEqual(result["edge"], {"tested": 2, "failed": 2})
        self.assertEqual(result["center"], {"tested": 2, "failed": 1})

    def test_all_pass_with_bom_and_rectangular_die_grid(self):
        result = analyze("\ufeffx,y,result\r\n7,2,PASS\r\n", 8, 3, 4)
        self.assertEqual(result["tested"], 1)
        self.assertEqual(result["edge"], {"tested": 1, "failed": 0})
        self.assertEqual(result["center"], {"tested": 0, "failed": 0})
        self.assertEqual(result["measured"], [23])
        self.assertEqual(result["clusters"], [])

    def test_malformed_and_out_of_range_data(self):
        for csv, message in (
            ("x,y,value\n", "header"),
            ("x,y,result\n", "at least one"),
            (SMALL + "1,1,pass\n", "more than once"),
            (SMALL + "5,1,fail\n", "outside"),
            (SMALL + "-1,1,pass\n", "whole coordinates"),
            (SMALL + "1,0,maybe\n", "pass or fail"),
            (SMALL + '1,0,"pass\n', "Malformed CSV"),
            (SMALL + "\n" * 100_001, "100 KB"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                analyze(csv, 5, 5, 4)
        with self.assertRaisesRegex(ValueError, "whole numbers"):
            analyze(SMALL, True, 5, 4)

    def test_native_protocol_rejects_duplicate_input(self):
        result = subprocess.run(
            [str(BINARY)], input="5 5 4 2\n1 2 0\n1 2 1\n", text=True,
            capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate", result.stderr)

    def test_cli_outputs_real_native_results(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scan.csv"
            path.write_text(SMALL, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "waferlens", "analyze", str(path),
                 "--width", "5", "--height", "5", "--neighbors", "8"],
                cwd=ROOT, capture_output=True, text=True, check=True, timeout=10,
            )
            self.assertEqual(json.loads(result.stdout), analyze(SMALL, 5, 5, 8))


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(timeout=3)

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def post(self, payload):
        return self.request(
            "POST", "/api/analyze", json.dumps(payload),
            {"Content-Type": "application/json"},
        )

    def test_ui_assets(self):
        for path, expected in (
            ("/", b"Wafer defect analysis"),
            ("/style.css", b"prefers-reduced-motion"),
            ("/app.js", b"/api/analyze"),
        ):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, HTTPStatus.OK)
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertIn(expected, body)
        self.assertEqual(self.request("GET", "/../../native/cluster.cpp")[0], 404)

    def test_sample_through_http_and_native(self):
        status, _, body = self.request("GET", "/api/sample?profile=diagonal")
        self.assertEqual(status, HTTPStatus.OK)
        example = json.loads(body)
        self.assertEqual(example, sample("diagonal"))
        payload = {name: example[name] for name in ("csv", "width", "height")}
        four = json.loads(self.post({**payload, "neighbors": 4})[2])
        status, _, body = self.post({**payload, "neighbors": 8})
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(len(four["clusters"]), 12)
        self.assertEqual(len(json.loads(body)["clusters"]), 1)
        self.assertEqual(json.loads(body)["clusters"][0]["size"], 12)

    def test_invalid_request(self):
        status, _, body = self.post({"width": 5, "height": 5, "neighbors": 5, "csv": SMALL})
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)
        self.assertIn("Choose 4- or 8-neighbor", json.loads(body)["error"])
        self.assertEqual(self.request("POST", "/api/analyze", "text")[0], 415)
        self.assertEqual(self.request("GET", "/api/sample?profile=unknown")[0], 400)
        status, _, _ = self.request(
            "POST", "/api/analyze", b"x" * 128_001, {"Content-Type": "application/json"},
        )
        self.assertEqual(status, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)


if __name__ == "__main__":
    unittest.main()
