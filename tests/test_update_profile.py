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
        for path in ("README.md", "profile-preview.html", "assets/activity.svg"):
            shutil.copyfile(profile.ROOT / path, self.root / path)

    def test_update_all_views_and_repeat(self):
        with patch.object(profile, "collect", return_value=(self.days, self.stars)):
            profile.update(self.root, self.end)

        readme = (self.root / "README.md").read_text()
        self.assertIn("30d · 2028-02-29", readme)
        self.assertIn("60 commits, 30 PRs merged, 0 issue replies", readme)
        self.assertIn("730 commits", readme)
        self.assertIn("10,000", readme)
        chart = ET.parse(self.root / "assets/activity.svg")
        self.assertEqual(len(chart.findall(".//{*}rect")), 90)
        self.assertEqual([el.text for el in chart.findall('.//{*}text[@class="count"]')], ["60", "30", "0"])
        html = (self.root / "profile-preview.html").read_text()
        for view in (html, readme):
            self.assertIn("https://mossx.ai", view)
            self.assertIn("https://github.com/canisminor1990/canisminor1990", view)
            self.assertIn("An indie developer from China", view)
        for field, value in (("days", self.days), ("stars", self.stars)):
            data = re.search(rf"const {field} = (.*?);", html, flags=re.S)
            self.assertEqual(json.loads(data[1]), value)
        for file, content in profile.render(self.root, self.end, self.days, self.stars).items():
            self.assertNotRegex(content, r"[\u3400-\u9fff]")
            self.assertEqual((self.root / file).read_text(), content)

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
