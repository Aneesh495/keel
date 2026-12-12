"""Check the CLI's synthetic chart as a GeoJSON consumer."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools" / "s57_chart_compiler.py"


def chart(fmt):
    return json.loads(subprocess.check_output(
        [sys.executable, str(TOOL), "--format", fmt], text=True
    ))


class GeoJsonTest(unittest.TestCase):
    def test_exterior_rings_are_closed_counterclockwise_and_lon_first(self):
        raw = chart("json")
        areas = {area["name"]: area for area in raw["traffic_lanes"] + raw["depth_contours"]}
        rings = {
            feature["properties"]["name"]: feature["geometry"]["coordinates"][0]
            for feature in chart("geojson")["features"]
            if feature["geometry"]["type"] == "Polygon"
        }
        self.assertEqual(set(rings), set(areas))
        for name, ring in rings.items():
            with self.subTest(area=name):
                self.assertEqual(ring[0], ring[-1])
                self.assertEqual(
                    {tuple(p) for p in ring[:-1]},
                    {(lon, lat) for lat, lon in areas[name]["polygon"]},
                )
                twice_area = sum(
                    x0 * y1 - x1 * y0
                    for (x0, y0), (x1, y1) in zip(ring, ring[1:])
                )
                self.assertGreater(twice_area, 0, "clockwise exterior ring")
