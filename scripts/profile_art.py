"""Draw the GitHub profile as self-contained SVGs, one per link or chart."""

import base64
import datetime as dt
from bisect import bisect_right
from html import escape

# Match the thresholds, icons and theme colors in profile-preview.html.
ROWS = (
    ("commits", "Commits", (1, 5, 11, 20, 30, 60),
     "e0f5e9 b5ebce 77d6a1 40bc78 209858 117444",
     "1e4936 265e42 2b8052 32ae6e 4cd480 8cefa0",
     '<circle cx="12" cy="12" r="5"/><path d="M2 12h5m10 0h5"/>'),
    ("prs", "PRs merged", (1, 2, 4, 6, 9, 12),
     "eee9fe e1d4fc c4aafa ac85ef 925be0 743fc2",
     "403556 514174 68529a 8567c6 a88dec cab0ff",
     '<circle cx="6" cy="5" r="2.5"/><circle cx="6" cy="19" r="2.5"/>'
     '<circle cx="18" cy="15" r="2.5"/><path d="M6 7.5v9M6 7.5C6 13 10 15 15.5 15"/>'),
    ("issues", "Issue replies", (1, 2, 3, 4, 6, 8),
     "ffebd9 ffdcba ffbf84 ffa05c f78138 da5d19",
     "523422 754728 a85821 d17633 f3904e ffbf88",
     '<path d="M21 11.5a9 9 0 0 1-13.4 7.86L3 20.8l1.45-4.5A9 9 0 1 1 21 11.5Z"/>'
     '<path d="M8 10h8m-8 4h5"/>'),
)
# Each description wraps at a natural break in the mobile version.
PROJECT_INFO = {
    "jetbrains-cc-gui": ("jetbrains-cc-gui", "jetbrains", "Use Claude Code and Codex", "in JetBrains IDEs."),
    "desktop-cc-gui": ("desktop-cc-gui", "desktop", "Manage AI coding sessions and", "review code changes."),
    "new-bot": ("New Bot", "new-bot", "Run background tasks with a team", "of AI assistants."),
}
NAME = "Hi, I’m Kunpeng Zhu"
BIO = ("An indie developer from China building", "things people around the world can use.")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
ARROW = '<path d="M5 19 19 5M6 5h13v13"/>'
GLOBE = '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>'
STAR = ('<path fill="#ffdc79" d="M11.1 3a1 1 0 0 1 1.8 0l2.6 5.4 6 .85a1 1 0 0 1 .5 1.7'
        'l-4.3 4.17 1 5.88a1 1 0 0 1-1.45 1L12 19.2 6.75 22A1 1 0 0 1 5.3 21l1-5.88'
        'L2 10.95a1 1 0 0 1 .5-1.7l6-.85z"/>')

# Paint the background too. Some Markdown editors apply a dark page theme
# while reporting a light color scheme to embedded images.
STYLE = """svg{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;
font-variant-numeric:tabular-nums;fill:#1d2025}
.paper{fill:#fff}.body{fill:#42474f}.muted{fill:#626974}.line{stroke:#e1e5ea}
.empty{fill:#eff1f4}.link{stroke:#626974}.star{stroke:#df9c20}
.commits{stroke:#218957}.prs{stroke:#8252c9}.issues{stroke:#d26529}
@media(prefers-color-scheme:dark){
svg{fill:#f0f3f6}.paper{fill:#0d1117}.body{fill:#d4dbe3}.muted{fill:#acb6c1}.line{stroke:#30363d}
.empty{fill:#242c36}.link{stroke:#acb6c1}
.commits{stroke:#51d091}.prs{stroke:#b99af9}.issues{stroke:#ff9c63}}"""


def canvas(width, height, title, parts, css=""):
    pad = 6 if width == 360 else 12
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="{-pad} 0 {width + 2 * pad} {height}" role="img">',
        f'<title>{escape(title)}</title>',
        f'<style>{STYLE}{css}</style>',
        f'<path class="paper" d="M{-pad} 0H{width + pad}V{height}H{-pad}Z"/>',
        *parts, '</svg>', '',
    ])


def text(x, y, value, size, style="ink", weight=400, anchor="start"):
    return (f'<text class="{style}" x="{x}" y="{y}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')


def icon(x, y, size, shape, style="link"):
    return (f'<g class="{style}" transform="translate({x} {y}) scale({size/24:.4f})" '
            f'fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="2">{shape}</g>')


def image(root, name, x, y, width, height):
    data = base64.b64encode((root / "assets" / (name + ".webp")).read_bytes()).decode("ascii")
    return (f'<image x="{x}" y="{y}" width="{width}" height="{height}" '
            f'xlink:href="data:image/webp;base64,{data}"/>')


def intro(root, mobile):
    if mobile:
        width, height, y = 360, 149, 121
        parts = [
            text(1, 28, NAME, 23, weight=700),
            text(1, 56, "An indie developer from China", 14, "body"),
            text(1, 76, "building things people around", 14, "body"),
            text(1, 96, "the world can use.", 14, "body"),
            image(root, "desk", 233, 33, 126, 64),
        ]
    else:
        width, height, y = 800, 174, 141
        parts = [
            text(1, 43, NAME, 36, weight=700),
            text(1, 79, BIO[0], 17, "body"),
            text(1, 104, BIO[1], 17, "body"),
            image(root, "desk", 537, 10, 262, 132),
        ]
    parts.extend([
        icon(1, y - 13, 16, GLOBE), text(24, y, "Personal blog", 14, "muted"),
        text(118, y, "mossx.ai", 14, weight=600), icon(183, y - 13, 16, ARROW),
        f'<path class="line" d="M0 {height - .5}H{width}"/>',
    ])
    return canvas(width, height, NAME + ". " + " ".join(BIO) + " Personal blog at mossx.ai", parts)


def project_heading(mobile):
    width = 360 if mobile else 800
    return canvas(width, 50, "Featured projects · All projects", [
        text(1, 35, "Featured projects", 20 if mobile else 22, weight=650),
        text(width - 22, 34, "All projects", 14, "muted", anchor="end"),
        icon(width - 16, 21, 16, ARROW),
    ])


def project(root, repo, count, mobile):
    name, logo, first, second = PROJECT_INFO[repo]
    width, height = (360, 94) if mobile else (800, 89)
    side, x, y = (39, 52, 30) if mobile else (46, 63, 38)
    pad = 0 if logo == "jetbrains" else 4
    logo_top = 17 if mobile else 21
    parts = [
        image(root, logo, 1 - pad, logo_top - pad, side + 2 * pad, side + 2 * pad),
        text(x, y, name, 16 if mobile else 18, weight=650),
    ]
    if mobile:
        parts.extend([text(x, 53, first, 14, "muted"), text(x, 73, second, 14, "muted")])
    else:
        parts.append(text(x, 62, f"{first} {second}", 15, "muted"))
    value = f"{count:,}"
    size, baseline = (14, y) if mobile else (16, 50)
    digits_width = size * (.61 * len(str(count)) + .3 * value.count(","))
    parts.extend([
        icon(round(width - digits_width - 24), baseline - size + 1, size + 2, STAR, "star"),
        text(width - 1, baseline, value, size, "body", 600, "end"),
    ])
    if repo != "new-bot":
        parts.append(f'<path class="line" d="M0 {height - .5}H{width}"/>')
    return canvas(width, height, f"{name} · {value} stars. {first} {second}", parts)


def chart(days, mobile=False):
    """One cell per calendar day, Monday through Sunday in each column."""
    dates = [dt.date.fromisoformat(day["date"]) for day in days]
    offset = dates[0].weekday()
    columns = (offset + len(days) + 6) // 7
    if mobile:
        width, height = 360, 296
        left, top, row_step, cell, radius = 1, 102, 56, 5.5, 1.3
    else:
        width, height = 800, 376
        left, top, row_step, cell, radius = 165, 61, 98, 9.5, 2.3
    step = (width - left) / columns
    end = dates[-1]
    caption = f"Past year · {MONTHS[end.month - 1]} {end.day}, {end.year}"
    parts = [
        text(1, 31, "Daily activity", 20 if mobile else 22, weight=650),
        text(width - 1, 30, caption, 13 if mobile else 14, "muted", anchor="end"),
    ]
    light, dark = [], []
    for row, (key, name, levels, colors, night_colors, shape) in enumerate(ROWS):
        for palette, rules in ((colors, light), (night_colors, dark)):
            for level, color in enumerate(palette.split(), 1):
                rules.append(f".r{row}l{level}{{fill:#{color}}}")
        y = top + row * row_step
        x, baseline = ((1, 117, 244)[row], 59) if mobile else (1, y + 31)
        parts.extend([
            icon(x, baseline - 14, 17 if mobile else 19, shape, key),
            text(x + (21 if mobile else 25), baseline, name, 14 if mobile else 16, "body"),
            text(x, baseline + (27 if mobile else 32), f"{sum(d[key] for d in days):,}",
                 23 if mobile else 26, "count", 650),
        ])
        for index, day in enumerate(days):
            week, weekday = divmod(index + offset, 7)
            level = bisect_right(levels, day[key])
            fill = f"r{row}l{level}" if level else "empty"
            x = left + week * step
            cy = y + weekday * (6.7 if mobile else 12)
            parts.append(f'<rect class="{fill}" x="{x:.2f}" y="{cy:.1f}" '
                         f'width="{cell}" height="{cell}" rx="{radius}"/>')

    starts = [i for i, date in enumerate(dates) if date.day == 1]
    for index in starts[::2 if mobile else 1]:
        week = (index + offset) // 7
        x = min(round(left + week * step), width - 25)
        parts.append(text(x, height - 13, MONTHS[dates[index].month - 1],
                          12 if mobile else 13, "muted"))
    palette = "".join(light) + "@media(prefers-color-scheme:dark){" + "".join(dark) + "}"
    return canvas(width, height, "Daily activity · " + caption, parts, palette)
