"""Refresh the GitHub README and the standalone interactive preview together."""

import datetime as dt
import json
import os
from bisect import bisect_right
from pathlib import Path

from .activity import BEIJING, PROJECTS, collect

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "zhukunpenglinyutong"
# The README uses the same thresholds as the interactive view.
ROWS = (
    ("commits", "Commits", (1, 5, 11, 20, 30, 60),
     "e0f5e9 b5ebce 77d6a1 40bc78 209858 117444"),
    ("prs", "PRs merged", (1, 2, 4, 6, 9, 12),
     "eee9fe e1d4fc c4aafa ac85ef 925be0 743fc2"),
    ("issues", "Issue replies", (1, 2, 3, 4, 6, 8),
     "ffebd9 ffdcba ffbf84 ffa05c f78138 da5d19"),
)


def replace_block(text, start, stop, body):
    """Refuse to overwrite a manually edited file with missing or duplicate markers."""
    if text.count(start) != 1:
        raise ValueError(f"Expected one {start} marker")
    before, tail = text.split(start)
    _, marker, after = tail.partition(stop)
    if not marker:
        raise ValueError(f"Missing {stop} after {start}")
    return before + start + body + stop + after


def chart(days, mobile=False):
    """GitHub README files cannot run the preview's JS. Draw the last 30 days as SVG."""
    width, height = (360, 131) if mobile else (800, 136)
    step, size = (12, 10) if mobile else (21, 16)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
        '<title>Commits, merged pull requests and issue replies over the past 30 days</title>',
        '<style>text{font:14px sans-serif;fill:#414852}.count{font-size:20px;font-weight:600}'
        '.date{font-size:13px;fill:#656b75}.empty{fill:#eff1f4}'
        '@media(prefers-color-scheme:dark){text{fill:#e6edf3}.date{fill:#acb6c1}.empty{fill:#30363d}}</style>',
    ]
    recent = days[-30:]
    for row, (key, label, thresholds, palette) in enumerate(ROWS):
        y = row * 16 + 64 if mobile else row * 36 + 15
        total = sum(day[key] for day in recent)
        colors = palette.split()
        x_label, y_label = (121 * row + 6, 12) if mobile else (8, y)
        x_count, y_count, anchor = (x_label - 5, 44, "start") if mobile else (155, y+7, "end")
        svg.extend([
            f'<circle cx="{x_label}" cy="{y_label}" r="5" fill="#{colors[4]}"/>',
            f'<text x="{x_label+13}" y="{y_label+6}">{label}</text>',
            f'<text class="count" x="{x_count}" y="{y_count}" text-anchor="{anchor}">{total:,}</text>',
        ])
        for index, day in enumerate(recent):
            x = (1 if mobile else 173) + index * step
            level = bisect_right(thresholds, day[key])
            color = f'fill="#{colors[level-1]}"' if level else 'class="empty"'
            svg.append(f'<rect x="{x}" y="{y-size//2}" width="{size}" height="{size}" rx="{size//4}" {color}/>')
    ticks = (0, 10, 20, 29) if mobile else (0, 5, 10, 15, 20, 25, 29)
    for i in ticks:
        label = recent[i]["date"][5:].replace("-", "/")
        x = max(21, min((6 if mobile else 181) + i * step, width - 21))
        svg.append(f'<text class="date" x="{x}" y="123" text-anchor="middle">{label}</text>')
    return "\n".join(svg + ["</svg>", ""])


def activity_summary(days):
    def summary(length):
        values = [sum(day[key] for day in days[-length:]) for key, *_ in ROWS]
        return "{:,} commits, {:,} PRs merged, {:,} issue replies".format(*values)

    as_of = days[-1]["date"]
    ranges = "\n".join(
        f"- **{title}** · {summary(n)}" for n, title in
        [(7, "7 days"), (90, "90 days"), (180, "180 days"), (365, "1 year")]
    )
    return f"""
### Daily activity <sub>30d · {as_of}</sub>

<picture>
  <source media="(max-width: 620px)" srcset="assets/activity-mobile.svg">
  <img src="assets/activity.svg" alt="{summary(30)}">
</picture>

<details>
<summary>More ranges and notes</summary>

{ranges}

I count commits I authored on public default branches and pull requests I merged. Multiple replies to the same issue count once per day. Days follow Beijing time (UTC+8).

Profile design inspired by [@canisminor1990’s GitHub profile](https://github.com/canisminor1990/canisminor1990).

</details>
"""


def render(root, end, days, stars):
    """Prepare all output in memory before touching the previous snapshot."""
    expected = [str(end - dt.timedelta(days=i)) for i in reversed(range(365))]
    if [day["date"] for day in days] != expected:
        raise ValueError("Expected one year of consecutive daily records")
    counts = [day[key] for day in days for key, *_ in ROWS]
    if set(stars) != set(PROJECTS) or any(
        type(v) is not int or v < 0 for v in counts + list(stars.values())
    ):
        raise ValueError("Invalid activity or star count")
    readme = (root / "README.md").read_text(encoding="utf-8")
    readme = replace_block(readme, "<!-- activity:start -->", "<!-- activity:end -->",
                           activity_summary(days))
    for name in PROJECTS:
        readme = replace_block(readme, f"<!-- stars:{name} -->", "<!-- /stars -->",
                               f"{stars[name]:,}")

    def compact(value):
        return json.dumps(value, separators=(",", ":"))

    star_json = compact({name: stars[name] for name in PROJECTS})
    records = ",\n      ".join(compact(day) for day in days)
    data = f"\n    const stars = {star_json};\n    const days = [\n      {records}\n    ];\n    "
    html = (root / "profile-preview.html").read_text(encoding="utf-8")
    html = replace_block(html, "// snapshot:start", "// snapshot:end", data)
    return {
        "README.md": readme,
        "profile-preview.html": html,
        "assets/activity.svg": chart(days),
        "assets/activity-mobile.svg": chart(days, mobile=True),
    }


def update(root, end):
    days, stars = collect(LOGIN, end)
    for path, content in render(root, end, days, stars).items():
        (root / path).write_text(content, encoding="utf-8")


def snapshot_day(root, today, scheduled):
    if not scheduled:
        return today
    # A manual refresh just after midnight may already include today's activity.
    html = (root / "profile-preview.html").read_text(encoding="utf-8")
    snapshot = html.split("// snapshot:start", 1)[1].split("// snapshot:end", 1)[0]
    days = json.loads(snapshot.split("const days = ", 1)[1].split(";", 1)[0])
    previous = dt.date.fromisoformat(days[-1]["date"])
    if previous > today:
        raise ValueError("Snapshot date is in the future")
    return max(previous, today - dt.timedelta(days=1))


if __name__ == "__main__":
    # Scheduled updates use complete days. Manual runs can preview today so far.
    today = dt.datetime.now(BEIJING).date()
    scheduled = os.getenv("GITHUB_EVENT_NAME") == "schedule"
    update(ROOT, snapshot_day(ROOT, today, scheduled))
