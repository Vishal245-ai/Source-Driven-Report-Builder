from __future__ import annotations

import cgi
import html
import os
import shutil
import tempfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .models import PipelineConfig
from .pipeline import DDRPipeline
from .utils import ensure_dir


BASE_DIR = Path(__file__).resolve().parents[2]
RUNS_DIR = ensure_dir(BASE_DIR / "demo_runs")


class DDRDemoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._respond(self._render_form())
            return
        if parsed.path == "/download":
            params = parse_qs(parsed.query)
            target = params.get("path", [""])[0]
            path = Path(target)
            if not path.exists() or not path.is_file():
                self.send_error(404, "File not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
            self.end_headers()
            self.wfile.write(path.read_bytes())
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/run":
            self.send_error(404)
            return

        form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD": "POST"})
        inspection = form["inspection"] if "inspection" in form else None
        thermal = form["thermal"] if "thermal" in form else None
        if not inspection or not thermal:
            self._respond(self._render_form("Both PDFs are required."))
            return

        run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir = ensure_dir(RUNS_DIR / run_id)
        inspection_path = run_dir / Path(inspection.filename).name
        thermal_path = run_dir / Path(thermal.filename).name
        inspection_path.write_bytes(inspection.file.read())
        thermal_path.write_bytes(thermal.file.read())

        config = PipelineConfig(inspection_pdf=inspection_path, thermal_pdf=thermal_path, output_dir=run_dir, debug=True)
        pipeline = DDRPipeline(config)
        _, report = pipeline.run()

        result = f"""
        <h2>Run Complete</h2>
        <p><strong>Synthesis mode:</strong> {html.escape(report.synthesis_mode)}</p>
        <p><a href="/download?path={html.escape(str(run_dir / 'report.html'))}">Download report.html</a></p>
        <p><a href="/download?path={html.escape(str(run_dir / 'report.pdf'))}">Download report.pdf</a></p>
        <p><a href="/download?path={html.escape(str(run_dir / 'evidence.json'))}">Download evidence.json</a></p>
        <p><a href="/download?path={html.escape(str(run_dir / 'report.json'))}">Download report.json</a></p>
        <p><a href="/">Run another file set</a></p>
        """
        self._respond(self._wrap_page(result))

    def log_message(self, format: str, *args) -> None:
        return

    def _respond(self, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _render_form(self, error: str | None = None) -> str:
        message = f"<p style='color:#8a2e2e'>{html.escape(error)}</p>" if error else ""
        return self._wrap_page(
            f"""
            <h1>DDR Report Demo</h1>
            <p>Upload the inspection and thermal PDFs to generate report artifacts.</p>
            {message}
            <form method="post" action="/run" enctype="multipart/form-data">
              <label>Inspection PDF<br><input type="file" name="inspection" accept=".pdf" required></label><br><br>
              <label>Thermal PDF<br><input type="file" name="thermal" accept=".pdf" required></label><br><br>
              <button type="submit">Generate DDR</button>
            </form>
            """
        )

    def _wrap_page(self, content: str) -> str:
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>DDR Demo</title>
  <style>
    body {{ font-family: Georgia, serif; background: #f2ece4; color: #1f2a33; padding: 32px; }}
    main {{ max-width: 760px; margin: 0 auto; background: #fffdf9; border-radius: 16px; padding: 24px; box-shadow: 0 10px 24px rgba(0,0,0,.08); }}
    button {{ background: #8b5e34; color: white; border: none; border-radius: 10px; padding: 12px 18px; cursor: pointer; }}
  </style>
</head>
<body><main>{content}</main></body></html>"""


def main(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = HTTPServer((host, port), DDRDemoHandler)
    print(f"DDR demo running on http://{host}:{port}")
    server.serve_forever()

