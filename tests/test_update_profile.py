"""Exercise the same templates and rendering code used by the workflow, offline."""

import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from scripts import update_profile as profile


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.end = dt.date(2028, 2, 29)
        self.days = [
            {"date": str(self.end - dt.timedelta(days=i)), "commits": 2, "prs": 1, "issues": 0}
            for i in reversed(range(365))
        ]
        self.stars = dict(zip(profile.PROJECTS, [10000, 3012, 201]))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "assets").mkdir()
        for asset in (profile.ROOT / "assets").glob("*.webp"):
            shutil.copyfile(asset, self.root / "assets" / asset.name)
        for path in ("README.md", "profile-preview.html", "assets/activity.svg"):
            shutil.copyfile(profile.ROOT / path, self.root / path)

    def test_update_all_views_and_repeat(self):
        with patch.object(profile, "collect", return_value=(self.days, self.stars)):
            profile.update(self.root, self.end)

        readme = (self.root / "README.md").read_text()
        self.assertIn("past year, 2027-03-02 to 2028-02-29", readme)
        self.assertIn("730 commits, 365 PRs merged, 0 issue replies", readme)
        self.assertIn("10,000 stars", readme)
        self.assertNotIn("More ranges", readme)
        for suffix in ("", "-mobile"):
            chart = ET.parse(self.root / f"assets/activity{suffix}.svg")
            self.assertEqual(len(chart.findall(".//{*}rect")), 3 * 365)
            totals = [el.text for el in chart.findall('.//{*}text[@class="count"]')]
            self.assertEqual(totals, ["730", "365", "0"])
            for repo, stars in self.stars.items():
                self.assertIn(f'href="https://github.com/{profile.LOGIN}/{repo}"', readme)
                row = ET.parse(self.root / f"assets/{repo}{suffix}.svg")
                count = row.find('.//{*}text[@text-anchor="end"]')
                self.assertEqual(count.text, f"{stars:,}")
        sources = re.findall(r'(?:src|srcset)="(assets/[^"]+)"', readme)
        self.assertEqual(len(set(sources)), 12)
        for source in sources:
            svg = ET.parse(self.root / source)
            style = svg.find("{*}style").text
            self.assertIn("prefers-color-scheme:dark", style)
            # Let the page show through on both standard and dimmed GitHub themes.
            self.assertIsNone(svg.find('.//*[@class="paper"]'), source)
            self.assertNotRegex(style, r"background(?:-color)?\s*:", source)
        html = (self.root / "profile-preview.html").read_text()
        self.assertNotIn("data-range", html)
        for view in (html, readme):
            self.assertNotRegex(view, r"\b(7|30|90|180) days\b")
            self.assertIn("https://mossx.ai", view)
            self.assertIn("https://github.com/canisminor1990/canisminor1990", view)
            self.assertIn("An indie developer from China", view)
        for field, value in (("days", self.days), ("stars", self.stars)):
            data = re.search(rf"const {field} = (.*?);", html, flags=re.S)
            self.assertEqual(json.loads(data[1]), value)
        for file, content in profile.render(self.root, self.end, self.days, self.stars).items():
            self.assertNotRegex(content, r"[\u3400-\u9fff]")
            self.assertEqual((self.root / file).read_text(), content)

    def test_week_columns_and_year_boundaries(self):
        # For each possible first weekday, partial weeks must leave gaps
        # without clipping either edge or shifting cells between metrics.
        for delta in range(7):
            start = dt.date(2028, 1, 3) + dt.timedelta(days=delta)
            days = [dict(day, date=str(start + dt.timedelta(days=i)))
                    for i, day in enumerate(self.days)]
            days[0]["issues"] = 1
            days[-1]["issues"] = 8
            for mobile in (False, True):
                chart = ET.fromstring(profile.art.chart(days, mobile))
                left, _, width, _ = map(float, chart.get("viewBox").split())
                cells = chart.findall(".//{*}rect")
                self.assertEqual(len({(c.get("x"), c.get("y")) for c in cells}), 1095)
                self.assertEqual(cells[-365].get("class"), "r2l1")
                self.assertEqual(cells[-1].get("class"), "r2l6")
                self.assertEqual(cells[0].get("y"), cells[364].get("y"))
                self.assertEqual(cells[0].get("x"), cells[6 - delta].get("x"))
                self.assertNotEqual(cells[0].get("x"), cells[7 - delta].get("x"))
                self.assertTrue(all(float(c.get("x")) + float(c.get("width")) <= left + width
                                    for c in cells))

    def test_never_write_a_partial_snapshot(self):
        old = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        for bad in ((self.days[1:], self.stars), (self.days, {})):
            with patch.object(profile, "collect", return_value=bad), self.assertRaises(ValueError):
                profile.update(self.root, self.end)
            self.assertTrue(all(path.read_bytes() == data for path, data in old.items()))

    def test_scheduled_run_cannot_roll_back_an_early_manual_refresh(self):
        with patch.object(profile, "collect", return_value=(self.days, self.stars)):
            profile.update(self.root, self.end)
        later = self.end + dt.timedelta(days=2)
        self.assertEqual(profile.snapshot_day(self.root, self.end, scheduled=True), self.end)
        self.assertEqual(profile.snapshot_day(self.root, later, scheduled=True), later - dt.timedelta(days=1))
        self.assertEqual(profile.snapshot_day(self.root, later, scheduled=False), later)

    def test_missing_markers_leave_other_files_untouched(self):
        readme = self.root / "README.md"
        before = readme.read_bytes()
        (self.root / "profile-preview.html").write_text("template without a data region")
        with patch.object(profile, "collect", return_value=(self.days, self.stars)), self.assertRaises(ValueError):
            profile.update(self.root, self.end)
        self.assertEqual(readme.read_bytes(), before)
