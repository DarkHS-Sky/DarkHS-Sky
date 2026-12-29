#!/usr/bin/env python3
"""Generate self-contained GitHub profile stat cards (dark & light) from real GitHub data.

- Uses only the Python standard library.
- Reads GITHUB_TOKEN (or GH_TOKEN) from environment. Never prints tokens.
- Aggregates private repository metrics into totals only; never writes private repo
  names, descriptions, or per-repo counts into any output file.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

LOGIN = os.environ.get("PROFILE_LOGIN", "DarkHS-Sky")
TIMEZONE = os.environ.get("PROFILE_TIMEZONE", "Asia/Shanghai")
OUT_DIR = Path(os.environ.get("PROFILE_OUT_DIR", "profile"))
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

if not TOKEN:
    sys.exit("GITHUB_TOKEN (or GH_TOKEN) is required")

# Palette validated for CVD separation & contrast on #0d1117 / #ffffff (dataviz validator).
DARK = {
    "bg": "#0d1117",
    "surface2": "#161b22",
    "border": "#30363d",
    "text": "#f0f6fc",
    "muted": "#8b949e",
    "accent": "#f97316",
    "s1": "#338ced",
    "s2": "#e76624",
    "s3": "#00a888",
    "other": "#6e7681",
    "track": "#21262d",
}

LIGHT = {
    "bg": "#ffffff",
    "surface2": "#f6f8fa",
    "border": "#d0d7de",
    "text": "#1f2328",
    "muted": "#656d76",
    "accent": "#ea580c",
    "s1": "#257de0",
    "s2": "#f47230",
    "s3": "#00b894",
    "other": "#8c959f",
    "track": "#eff1f3",
}


def api_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "profile-readme-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def graphql(query: str, variables: dict | None = None) -> dict:
    body = api_json(
        "https://api.github.com/graphql",
        method="POST",
        payload={"query": query, "variables": variables or {}},
    )
    if body.get("errors"):
        raise RuntimeError(f"GraphQL error: {body['errors'][0].get('message')}")
    return body["data"]


# Markup / build-script extensions that dilute "language" donut charts
EXCLUDE_LANGS = {
    "HTML", "CSS", "SCSS", "Less", "Shell", "Dockerfile", "Makefile",
    "Markdown", "PLpgSQL", "SQL", "Batchfile", "PowerShell", "Nix", "YAML",
}


def collect_stats() -> dict:
    # 1. Owned non-fork repositories (includes private when token has access)
    lang_bytes: dict[str, int] = {}
    page_info = {"hasNextPage": True, "endCursor": None}
    nonfork_total = 0
    nonfork_private = 0
    public_stars = 0

    q_repos = """
    query($cursor: String) {
      viewer {
        repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
          totalCount
          nodes {
            isPrivate
            stargazerCount
            languages(first: 15, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name } }
            }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    }
    """
    while page_info["hasNextPage"]:
        data = graphql(q_repos, {"cursor": page_info["endCursor"]})["viewer"]["repositories"]
        nonfork_total = data["totalCount"]
        for repo in data["nodes"]:
            if repo["isPrivate"]:
                nonfork_private += 1
            else:
                public_stars += 0  # summed below via stars
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                if name in EXCLUDE_LANGS:
                    continue
                lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]
        page_info = data["pageInfo"]

    # 2. Profile basics + last-year contribution calendar
    q_user = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        followers { totalCount }
        repositories(privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false, first: 100) {
          nodes { stargazerCount }
          totalCount
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    u = graphql(q_user, {"login": LOGIN})["user"]
    public_nonfork = u["repositories"]["totalCount"]
    public_stars = sum(r["stargazerCount"] for r in u["repositories"]["nodes"])
    followers = u["followers"]["totalCount"]
    year_contribs = u["contributionsCollection"]["contributionCalendar"]["totalContributions"]

    days = [
        day
        for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]
        for day in w["contributionDays"]
    ]
    by_date = {d["date"]: d["contributionCount"] for d in days}
    dates_sorted = sorted(by_date.keys())
    active_days = sum(1 for v in by_date.values() if v > 0)

    # Daily longest streak & current streak (Asia/Shanghai)
    tz = ZoneInfo(TIMEZONE)
    today = dt.datetime.now(tz).date()
    cur_streak = 0
    cursor_d = today
    if by_date.get(str(cursor_d), 0) == 0:
        cursor_d -= dt.timedelta(days=1)
    while by_date.get(str(cursor_d), 0) > 0:
        cur_streak += 1
        cursor_d -= dt.timedelta(days=1)

    longest = run = 0
    for s in dates_sorted:
        if by_date[s] > 0:
            run += 1
            longest = max(longest, run)
        else:
            run = 0

    # Weekly streak: consecutive weeks with at least one contribution.
    # A week with no commits *yet* (e.g. early Monday) doesn't break the streak.
    week_sums = [sum(c["contributionCount"] for c in w["contributionDays"]) for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]]
    weekly_streak = 0
    for i, ws in enumerate(reversed(week_sums)):
        if ws > 0:
            weekly_streak += 1
        elif i == 0:
            continue  # current week still in progress
        else:
            break

    # 3. All-time authored commits across public + private repos (Search API)
    search = api_json(
        f"https://api.github.com/search/commits?q=author:{LOGIN}&per_page=1",
        method="GET",
    )
    total_commits = int(search.get("total_count", 0))

    total_lang_bytes = sum(lang_bytes.values()) or 1
    top_langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])
    top3 = top_langs[:3]
    other_bytes = sum(v for _, v in top_langs[3:])
    lang_items = [
        {"name": name, "bytes": val, "pct": round(val * 100 / total_lang_bytes, 1)}
        for name, val in top3
    ]
    other_pct = round(100.0 - sum(x["pct"] for x in lang_items), 1)
    if other_pct > 0.05:
        lang_items.append({"name": "Other", "bytes": other_bytes, "pct": other_pct, "is_other": True})

    return {
        "login": LOGIN,
        "year_contributions": year_contribs,
        "total_commits": total_commits,
        "active_days": active_days,
        "longest_streak": longest,
        "cur_streak": cur_streak,
        "weekly_streak": weekly_streak,
        "nonfork_total": nonfork_total,
        "nonfork_public": public_nonfork,
        "nonfork_private": nonfork_private,
        "public_stars": public_stars,
        "followers": followers,
        "langs": lang_items,
        "generated_at": dt.datetime.now(tz).strftime("%Y-%m-%d"),
    }


# Minimal clean line icons (24x24 stroke paths), drawn in accent color
ICONS = {
    "contrib": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "commit": '<circle cx="12" cy="12" r="3"/><path d="M12 2v7M12 15v7M2 12h7M15 12h7"/>',
    "flame": '<path d="M12 2c1 4-4 6-4 11a4 4 0 0 0 8 0c0-2-1-3-1-3s3 1 3 5a6 6 0 0 1-12 0C6 9 11 7 12 2z"/>',
    "trophy": '<path d="M8 4h8v5a4 4 0 0 1-8 0V4z"/><path d="M8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v5M8 20h8M10 18h4"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/>',
    "repo": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V4H6.5A2.5 2.5 0 0 0 4 6.5v13z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
}


def fmt(n: int) -> str:
    return f"{n:,}"


def svg_header(width: int, height: int, pal: dict) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">
  <defs>
    <style>
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }}
      .title {{ font-size: 17px; font-weight: 700; fill: {pal["text"]}; }}
      .sub {{ font-size: 11.5px; font-weight: 400; fill: {pal["muted"]}; }}
      .val {{ font-size: 25px; font-weight: 700; fill: {pal["text"]}; }}
      .lbl {{ font-size: 13px; font-weight: 500; fill: {pal["muted"]}; }}
      .legend {{ font-size: 14px; font-weight: 500; fill: {pal["text"]}; }}
      .pct {{ font-size: 14px; font-weight: 600; fill: {pal["muted"]}; font-variant-numeric: tabular-nums; }}
    </style>
  </defs>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="{pal["bg"]}" stroke="{pal["border"]}" stroke-width="1"/>
'''


def icon_el(kind: str, x: float, y: float, color: str) -> str:
    return (
        f'<g transform="translate({x},{y}) scale(0.82)" fill="none" stroke="{color}" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[kind]}</g>'
    )


def render_stats_svg(s: dict, pal: dict) -> str:
    w, h = 495, 236
    parts = [svg_header(w, h, pal)]
    parts.append(f'<text x="22" y="32" class="sans title">GitHub Stats · 概览</text>')
    parts.append(
        f'<text x="{w - 22}" y="32" text-anchor="end" class="sans sub">含私有仓库贡献 · 每日自动更新</text>'
    )
    parts.append(f'<line x1="20" y1="45" x2="{w - 20}" y2="45" stroke="{pal["border"]}" stroke-width="1"/>')

    tiles = [
        ("contrib", fmt(s["year_contributions"]), "近一年总贡献"),
        ("commit", fmt(s["total_commits"]), "累计代码提交"),
        ("calendar", fmt(s["active_days"]), "近一年活跃天数"),
        ("trophy", fmt(s["longest_streak"]), "最长连续天数"),
        ("flame", fmt(s["weekly_streak"]), "连续活跃周数"),
        ("repo", f'{s["nonfork_total"]} <tspan font-size="13" font-weight="500" fill="{pal["muted"]}">({s["nonfork_private"]} 私有)</tspan>', "独立项目仓库"),
    ]
    col_w = (w - 44) / 3
    for idx, (ic, val, lbl) in enumerate(tiles):
        col = idx % 3
        row = idx // 3
        cx = 22 + col * col_w
        cy = 62 + row * 80
        # Soft tile surface (1px gap from siblings)
        parts.append(
            f'<rect x="{cx:.1f}" y="{cy}" width="{col_w - 8:.1f}" height="68" rx="8" fill="{pal["surface2"]}"/>'
        )
        parts.append(icon_el(ic, cx + 10, cy + 9, pal["accent"]))
        parts.append(f'<text x="{cx + 34:.1f}" y="{cy + 34}" class="sans val">{val}</text>')
        parts.append(f'<text x="{cx + 12:.1f}" y="{cy + 57}" class="sans lbl">{lbl}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def render_langs_svg(s: dict, pal: dict) -> str:
    w, h = 495, 236
    parts = [svg_header(w, h, pal)]
    parts.append(f'<text x="22" y="32" class="sans title">Most Used Languages · 主力语言</text>')
    parts.append(
        f'<text x="{w - 22}" y="32" text-anchor="end" class="sans sub">按原创仓库代码量统计（含私有）</text>'
    )
    parts.append(f'<line x1="20" y1="45" x2="{w - 20}" y2="45" stroke="{pal["border"]}" stroke-width="1"/>')

    colors = [pal["s1"], pal["s2"], pal["s3"], pal["other"]]

    # Stacked horizontal bar with 2px surface gaps and rounded outer ends
    bar_x, bar_y, bar_w, bar_h = 22, 62, w - 44, 16
    clip_id = "barclip" if pal is DARK else "barclipL"
    parts.append(
        f'<defs><clipPath id="{clip_id}"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4"/></clipPath></defs>'
    )
    parts.append(f'<g clip-path="url(#{clip_id})">')
    x = bar_x
    for i, item in enumerate(s["langs"]):
        seg_w = bar_w * (item["pct"] / 100.0)
        parts.append(
            f'<rect x="{x:.2f}" y="{bar_y}" width="{max(seg_w - 2, 1):.2f}" height="{bar_h}" fill="{colors[i]}"/>'
        )
        x += seg_w
    parts.append("</g>")

    # Legend / direct labels (4 rows -> 2x2 grid for compactness and balance)
    for i, item in enumerate(s["langs"]):
        col = i % 2
        row = i // 2
        lx = 24 + col * 236
        ly = 112 + row * 48
        parts.append(f'<rect x="{lx}" y="{ly - 11}" width="11" height="11" rx="3" fill="{colors[i]}"/>')
        parts.append(f'<text x="{lx + 19}" y="{ly}" class="sans legend">{item["name"]}</text>')
        parts.append(f'<text x="{lx + 206}" y="{ly}" text-anchor="end" class="sans pct">{item["pct"]:.1f}%</text>')

    parts.append(
        f'<text x="22" y="220" class="sans sub">基于全部 {s["nonfork_total"]} 个非 Fork 原创仓库（含 {s["nonfork_private"]} 个私有仓库）代码字节数汇总</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def recolor_snake(svg_text: str, pal_name: str) -> str:
    """Apply theme-matched orange-snake palette to snk SVG CSS variables."""
    if pal_name == "dark":
        # GitHub-like dark cells (sequential single hue) + flame orange snake
        vars_css = (
            "--cb:#0d1117;--cs:#fdba74;--ce:#161b22;"
            "--c0:#161b22;--c1:#7c2d12;--c2:#c2410c;--c3:#f97316;--c4:#fb923c"
        )
    else:
        vars_css = (
            "--cb:#ffffff;--cs:#ea580c;--ce:#ebedf0;"
            "--c0:#ebedf0;--c1:#ffedd5;--c2:#fdba74;--c3:#f97316;--c4:#c2410c"
        )
    start = svg_text.find(":root{")
    if start != -1:
        end = svg_text.find("}", start)
        svg_text = svg_text[: start + 6] + vars_css + svg_text[end:]
    return svg_text


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = collect_stats()
    (OUT_DIR / "stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "stats-dark.svg").write_text(render_stats_svg(stats, DARK), encoding="utf-8")
    (OUT_DIR / "stats-light.svg").write_text(render_stats_svg(stats, LIGHT), encoding="utf-8")
    (OUT_DIR / "langs-dark.svg").write_text(render_langs_svg(stats, DARK), encoding="utf-8")
    (OUT_DIR / "langs-light.svg").write_text(render_langs_svg(stats, LIGHT), encoding="utf-8")

    # Recolor snake SVGs if present
    for mode in ("dark", "light"):
        p = OUT_DIR / f"snake-{mode}.svg"
        if p.exists():
            p.write_text(recolor_snake(p.read_text(encoding="utf-8"), mode), encoding="utf-8")

    print(
        f"[ok] stats={stats['year_contributions']} commits={stats['total_commits']} "
        f"langs={[(l['name'], l['pct']) for l in stats['langs']]}"
    )


if __name__ == "__main__":
    main()
