"""Refresh the GitHub README and the standalone interactive preview together."""

import datetime as dt
import json
import os
from html import escape
from pathlib import Path

from .activity import BEIJING, PROJECTS, collect
from . import profile_art as art

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "zhukunpenglinyutong"


def replace_block(text, start, stop, body):
    """Refuse to overwrite a manually edited file with missing or duplicate markers."""
    if text.count(start) != 1:
        raise ValueError(f"Expected one {start} marker")
    before, tail = text.split(start)
    _, marker, after = tail.partition(stop)
    if not marker:
        raise ValueError(f"Missing {stop} after {start}")
    return before + start + body + stop + after


def picture(asset, alt, link=None):
    """Keep the whole row clickable and include a text alternative for screen readers."""
    body = (
        f'<picture>\n'
        f'  <source media="(max-width: 620px)" srcset="assets/{asset}-mobile.svg">\n'
        f'  <img width="100%" align="top" src="assets/{asset}.svg" alt="{escape(alt)}">\n'
        f'</picture>'
    )
    return f'<a href="{escape(link)}">{body}</a>' if link else body


def profile_markup(days, stars):
    totals = [sum(day[key] for day in days) for key, *_ in art.ROWS]
    summary = ("Daily activity over the past year, {} to {}. "
               "{:,} commits, {:,} PRs merged, {:,} issue replies.").format(
                   days[0]["date"], days[-1]["date"], *totals)
    github = f"https://github.com/{LOGIN}"
    blog = f"{art.NAME}. {' '.join(art.BIO)} Personal blog at mossx.ai"
    intro = picture("intro", blog, "https://mossx.ai")
    activity = picture("activity", summary)
    projects = [picture("projects", "Featured projects · All projects",
                        github + "?tab=repositories&type=source&sort=stargazers")]
    for repo in PROJECTS:
        name, _, first, second = art.PROJECT_INFO[repo]
        alt = f"{name} · {stars[repo]:,} stars. {first} {second}"
        projects.append(picture(repo, alt, f"{github}/{repo}"))
    rows = "\n".join(projects)
    return f"""
<p>
{intro}
</p>

<p>
{activity}
</p>

<details>
<summary>Activity notes and credits</summary>

Each square represents one day in Beijing time (UTC+8). Each column runs from Monday to Sunday.

I count commits I authored on public default branches and pull requests I merged. Multiple replies to the same issue count once per day.

Profile design inspired by [@canisminor1990’s GitHub profile](https://github.com/canisminor1990/canisminor1990).

</details>

<p>
{rows}
</p>
"""


def render(root, end, days, stars):
    """Prepare all output in memory before touching the previous snapshot."""
    expected = [str(end - dt.timedelta(days=i)) for i in reversed(range(365))]
    if [day["date"] for day in days] != expected:
        raise ValueError("Expected one year of consecutive daily records")
    counts = [day[key] for day in days for key, *_ in art.ROWS]
    if set(stars) != set(PROJECTS) or any(
        type(v) is not int or v < 0 for v in counts + list(stars.values())
    ):
        raise ValueError("Invalid activity or star count")
    readme = (root / "README.md").read_text(encoding="utf-8")
    readme = replace_block(readme, "<!-- profile:start -->", "<!-- profile:end -->",
                           profile_markup(days, stars))

    def compact(value):
        return json.dumps(value, separators=(",", ":"))

    star_json = compact({name: stars[name] for name in PROJECTS})
    records = ",\n      ".join(compact(day) for day in days)
    data = f"\n    const stars = {star_json};\n    const days = [\n      {records}\n    ];\n    "
    html = (root / "profile-preview.html").read_text(encoding="utf-8")
    html = replace_block(html, "// snapshot:start", "// snapshot:end", data)
    outputs = {"README.md": readme, "profile-preview.html": html}
    for mobile, suffix in ((False, ""), (True, "-mobile")):
        outputs[f"assets/intro{suffix}.svg"] = art.intro(root, mobile)
        outputs[f"assets/activity{suffix}.svg"] = art.chart(days, mobile)
        outputs[f"assets/projects{suffix}.svg"] = art.project_heading(mobile)
        for repo in PROJECTS:
            outputs[f"assets/{repo}{suffix}.svg"] = art.project(root, repo, stars[repo], mobile)
    return outputs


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
