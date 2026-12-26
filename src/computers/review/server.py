"""The review UI's server (spec S11 R5): a stdlib HTTP server on 127.0.0.1 and one page.

It serves the next unlabelled crop of the gold pool without its weak label, takes a label by keyboard, and grades
case-file verdicts. Every judgement is a line in the append-only label log. It never listens on another interface.
"""
from __future__ import annotations

import http.server
import json
import os
import re
import threading
from functools import cached_property
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import numpy as np

from computers.data import silver
from computers.review.labels import CROP_LABELS, DEFECT_TYPES, LabelLog
from computers.review.png import display, encode_png

__all__ = ["PAGE", "ReviewApp", "make_server"]

PAGE = Path(__file__).resolve().parents[3] / "apps" / "review" / "index.html"
_ID = re.compile(r"^C-[0-9a-f]{14}$")


class ReviewApp:
    """The data behind the UI. Separate from the HTTP layer so it can be tested directly."""

    def __init__(self, data_dir: str | os.PathLike[str], labeller: str, pool_version: int = 1) -> None:
        self.data_dir = Path(data_dir)
        self.pool_version = pool_version
        self.log = LabelLog(self.data_dir / "gold" / "labels.jsonl", labeller, pool_version)
        self._npz: dict[str, Any] = {}
        self._lock = threading.Lock()

    @cached_property
    def pool(self) -> list[dict[str, str]]:
        path = self.data_dir / "gold" / "review" / f"pool-v{self.pool_version}.json"
        return json.loads(path.read_text())["items"] if path.is_file() else []

    @cached_property
    def crops(self) -> dict[str, dict[str, Any]]:
        p = silver.silver_path(self.data_dir, "cutouts", "dev")
        if not p.is_file():
            return {}
        return {r["cutout_id"]: r for r in silver.read_table(p).to_pylist()}

    @cached_property
    def apass(self) -> dict[int, float | None]:
        out: dict[int, float | None] = {}
        for tile in ("m44", "tcrb"):
            p = silver.silver_path(self.data_dir, "stars", tile)
            if p.is_file():
                t = silver.read_table(p).to_pydict()
                out.update(zip(t["ref_number"], t["apass_b"], strict=True))
        return out

    def progress(self) -> dict[str, Any]:
        done = self.log.labelled("cutout")
        in_pool = [x for x in self.pool if x["cutout_id"] in done]
        counts: dict[str, int] = {}
        for x in in_pool:
            r = done[x["cutout_id"]]
            k = f"defect:{r['defect_type']}" if r["label"] == "defect" else r["label"]
            counts[k] = counts.get(k, 0) + 1
        return {"pool": len(self.pool), "labelled": len(in_pool), "counts": counts}

    def next_item(self, skip: int = 0) -> dict[str, Any] | None:
        """The next pool crop with no label by this labeller, skipping `skip` unlabelled ones. No weak label in the reply."""
        done = self.log.labelled("cutout")
        left = [x for x in self.pool if x["cutout_id"] not in done and x["cutout_id"] in self.crops]
        if not left:
            return None
        x = left[min(skip, len(left) - 1)]
        c = self.crops[x["cutout_id"]]
        return {
            "cutout_id": c["cutout_id"], "plate": c["exposure_id"], "series": c["series"], "year": round(c["year"], 2),
            "apass_b": self.apass.get(c["ref_number"]),
            "position": self.pool.index(x) + 1, "left": len(left), "progress": self.progress(),
        }  # fmt: skip  detected and found are hints, returned only after a label

    def crop_png(self, cutout_id: str, context: bool = False) -> bytes:
        if not _ID.match(cutout_id) or cutout_id not in self.crops:
            raise KeyError(cutout_id)
        c = self.crops[cutout_id]
        with self._lock:
            if c["path"] not in self._npz:
                self._npz[c["path"]] = np.load(self.data_dir / c["path"])
            arr = self._npz[c["path"]]["context" if context else "crops"][int(c["index"])]
        return encode_png(display(arr, zoom=3 if context else 5))

    def label(self, body: dict[str, Any]) -> dict[str, Any]:
        cid = str(body.get("target_id", ""))
        if cid not in self.crops:
            raise KeyError(cid)
        row = self.log.label_crop(cid, str(body.get("label")), body.get("defect_type"), body.get("note"))
        c = self.crops[cid]
        return {"ok": True, "line_id": row["line_id"], "progress": self.progress(),
                "hints": {"detected": bool(c["detected"]), "found": bool(c["found"])}}

    def undo(self) -> dict[str, Any]:
        r = self.log.undo()
        return {"ok": r is not None, "retracted": r["target_id"] if r else None, "progress": self.progress()}

    def verdicts(self) -> list[dict[str, Any]]:
        graded = self.log.labelled("verdict")
        out = []
        for base_dir in sorted((self.data_dir / "gold" / "case_files").glob("*")):
            for f in sorted(base_dir.glob("*.json")):
                case = json.loads(f.read_text())
                if not case.get("verdict"):
                    continue
                cid = f"{base_dir.name}/{case['candidate_id']}"
                v = case["verdict"]
                out.append({"case_id": cid, "headline": case["headline"], "verdict": v["verdict"], "cause": v["cause"], "rationale": v["rationale"],
                            "markdown": f"{base_dir.name}/{case['candidate_id']}.md", "grade": (graded.get(cid) or {}).get("label")})  # fmt: skip
        return out

    def case_markdown(self, rel: str) -> str:
        root = (self.data_dir / "gold" / "case_files").resolve()
        p = (root / rel).resolve()
        if root not in p.parents or p.suffix != ".md" or not p.is_file():
            raise KeyError(rel)
        return p.read_text()

    def grade(self, body: dict[str, Any]) -> dict[str, Any]:
        cid = str(body.get("case_id", ""))
        if cid not in {v["case_id"] for v in self.verdicts()}:
            raise KeyError(cid)
        self.log.grade(cid, str(body.get("grade")), body.get("reason"))
        return {"ok": True}


def make_server(app: ReviewApp, port: int = 8765) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(body)))
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: Any, status: int = 200) -> None:
            self._send(status, json.dumps(obj).encode(), "application/json")

        def do_GET(self) -> None:
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/":
                    return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                if u.path == "/api/next":
                    return self._json({"item": app.next_item(int(q.get("skip", ["0"])[0])), "progress": app.progress(),
                                       "labels": list(CROP_LABELS), "defect_types": list(DEFECT_TYPES)})  # fmt: skip
                m = re.match(r"^/api/crop/(C-[0-9a-f]{14})\.png$", u.path)
                if m:
                    return self._send(200, app.crop_png(m.group(1), q.get("ctx", ["0"])[0] == "1"), "image/png")
                if u.path == "/api/verdicts":
                    return self._json({"verdicts": app.verdicts()})
                if u.path == "/api/case":
                    return self._send(200, app.case_markdown(q.get("path", [""])[0]).encode(), "text/plain; charset=utf-8")
                return self._json({"error": "not found"}, 404)
            except KeyError as exc:
                return self._json({"error": f"unknown: {exc}"}, 404)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)

        def do_POST(self) -> None:
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                if self.path == "/api/label":
                    return self._json(app.label(body))
                if self.path == "/api/undo":
                    return self._json(app.undo())
                if self.path == "/api/grade":
                    return self._json(app.grade(body))
                return self._json({"error": "not found"}, 404)
            except KeyError as exc:
                return self._json({"error": f"unknown: {exc}"}, 404)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
