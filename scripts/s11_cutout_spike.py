"""Sprint 11 spike: fetch one DASCH cutout through the raw API and look at what comes back.

Throwaway (plan "Where things go"): writes only under data/spike/s11/. It answers: how long a cutout takes, how
big it is, whether its FITS header carries a usable WCS, how many catalog stars of the tile fall inside it, and
whether the star lands where the WCS says. Run: uv run --group spike python scripts/s11_cutout_spike.py
"""
from __future__ import annotations

import base64
import gzip
import io
import json
import os
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import requests
from astropy.io import fits
from astropy.wcs import WCS

OUT = Path("data/spike/s11")
KEY = os.environ.get("STARGLASS_API_KEY")
BASE = f"https://api.starglass.cfa.harvard.edu/{'full' if KEY else 'public'}"
T_CRB = (239.875665, 25.920231)
PLATE, SOLNUM = "ee02392", 0  # a plate of the 1946 eruption (exposure ee02392e0s0)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    headers = {"Accept": "application/json", "User-Agent": "computers-spike"}
    if KEY:
        headers["x-api-key"] = KEY
    body = {"plate_id": PLATE, "solution_number": SOLNUM, "center_ra_deg": T_CRB[0], "center_dec_deg": T_CRB[1]}
    t0 = time.time()
    r = requests.post(BASE + "/dasch/dr7/cutout", json=body, headers=headers, timeout=(10, 120))
    dt = time.time() - t0
    print(f"HTTP {r.status_code} in {dt:.1f} s, {len(r.content)} bytes, api {'full' if KEY else 'public'}")
    r.raise_for_status()
    raw = gzip.decompress(base64.b64decode(r.json()))
    (OUT / f"{PLATE}.fits").write_bytes(raw)
    with fits.open(io.BytesIO(raw)) as h:
        hdr, data = h[0].header, h[0].data
    print("shape", data.shape, "dtype", data.dtype, "FITS bytes", len(raw))
    keys = [k for k in hdr if k.startswith(("CTYPE", "CRVAL", "CRPIX", "CD", "PV", "A_", "B_", "WAT", "NAXIS"))]
    print("WCS keys:", keys[:40])
    w = WCS(hdr)
    print("WCS celestial:", w.has_celestial, "ctype", list(w.wcs.ctype))
    x, y = w.all_world2pix([[T_CRB[0], T_CRB[1]]], 0)[0]
    print(f"T CrB lands at pixel ({x:.1f}, {y:.1f}) of {data.shape[1]} x {data.shape[0]}")
    stars = pq.read_table("data/silver/stars/tile=tcrb.parquet", columns=["ref_number", "ra_deg", "dec_deg", "apass_b"]).to_pydict()
    px = w.all_world2pix(np.c_[stars["ra_deg"], stars["dec_deg"]], 0)
    inside = (px[:, 0] > 32) & (px[:, 0] < data.shape[1] - 32) & (px[:, 1] > 32) & (px[:, 1] < data.shape[0] - 32)
    print(f"patrol stars of the tile inside the cutout (32 px margin): {int(inside.sum())} of {len(px)}")
    # brightest pixel near T CrB's predicted position, as a check that the WCS is close
    xi, yi = round(x), round(y)
    win = data[max(0, yi - 25): yi + 26, max(0, xi - 25): xi + 26].astype(float)
    if win.size:
        jy, jx = np.unravel_index(np.argmax(np.abs(win - np.median(win))), win.shape)
        print(f"strongest pixel within 25 px of the prediction is {jx - min(25, xi):+d}, {jy - min(25, yi):+d} px away")
    (OUT / "spike.json").write_text(json.dumps({"seconds": dt, "bytes_response": len(r.content), "bytes_fits": len(raw),
                                                "shape": list(data.shape), "patrol_stars_inside": int(inside.sum())}, indent=1))


if __name__ == "__main__":
    main()
