"""Update the public calendar and language labels without rewriting curated content."""
from datetime import date
from html import escape
import json
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree

README = Path("README.md")
ASSETS = Path("assets/gold")
LINK = re.compile(r'<a href="https://github.com/([\w.-]+)/([\w.-]+)"><img src="assets/gold/([\w-]+)\.svg"')
LEVELS = {
    "NONE": "#292435", "FIRST_QUARTILE": "#75549e", "SECOND_QUARTILE": "#a074df",
    "THIRD_QUARTILE": "#c69afb", "FOURTH_QUARTILE": "url(#metal)",
}
DOTS = {"Dart": "#55c2ee", "TypeScript": "#789df1", "JavaScript": "url(#metal)", "Python": "#be95ff"}


def fetch(projects):
    fields = ['''user(login: "Dimanya-Perera") {
      contributionsCollection { contributionCalendar { weeks { contributionDays { date contributionLevel } } } }
    }''']
    for i, (owner, repo, _) in enumerate(projects):
        fields.append(f'''p{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(repo)}, followRenames: true) {{
          nameWithOwner isPrivate primaryLanguage {{ name }} languages {{ totalCount }}
        }}''')
    result = subprocess.run(
        ["gh", "api", "graphql", "--input", "-"],
        input=json.dumps({"query": "query {\n" + "\n".join(fields) + "\n}"}),
        capture_output=True, text=True, encoding="utf-8",
    )
    if not result.stdout:
        raise RuntimeError(result.stderr)
    response = json.loads(result.stdout)
    # GitHub can return partial data when a project is moved or made private.
    errors = response.get("errors", [])
    if not response.get("data") or (result.returncode and not errors):
        raise RuntimeError(result.stderr or str(errors))
    for error in errors:
        if error.get("type") != "NOT_FOUND":
            raise RuntimeError(error["message"])
    return response["data"]


def calendar(weeks):
    if not 52 <= len(weeks) <= 54:
        raise ValueError("Incomplete contribution calendar")
    rows = []
    last_month = -5
    spacing = min(16.6, 863.2 / (len(weeks) - 1))
    previous = None
    for col, week in enumerate(weeks):
        x = f"{21 + col * spacing:.1f}"
        for day in week["contributionDays"]:
            current = date.fromisoformat(day["date"])
            if previous and (current - previous).days != 1:
                raise ValueError("Gap in calendar")
            previous = current
            y = 44 + 16 * ((current.weekday() + 1) % 7)
            if current.day == 1 and col - last_month > 2 and col < len(weeks) - 2:
                rows.append(f'<text x="{x}" y="29" font-size="14" fill="#c5bbd9">{current:%b}</text>')
                last_month = col
            fill = LEVELS[day["contributionLevel"]]
            delay = 800 + col * 75 + (y - 44) * 4
            pos = f'x="{x}" y="{y}" width="13" height="13" rx="3"'
            rows.append(f'<rect {pos} fill="{fill}"/><rect class="wave" style="--delay:{delay}ms" {pos} fill="#bd94ff" opacity="0"/>')
    if len(rows) < 360:
        raise ValueError("Insufficient contribution data")
    return "\n" + "\n".join(rows) + "\n", previous.isoformat()


def refresh(md, projects, data):
    updates = {}
    weeks = data["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    grid, through = calendar(weeks)
    chart = ASSETS / "activity.svg"
    svg = chart.read_text(encoding="utf-8")
    start = svg.index('<g id="calendar">') + len('<g id="calendar">')
    end = svg.index('</g>', start)
    updates[chart] = svg[:start] + grid + svg[end:]
    md = re.sub(r"GitHub contribution calendar through \d{4}-\d\d-\d\d",
                "GitHub contribution calendar through " + through, md)
    for i, (owner, repo, slug) in enumerate(projects):
        info = data[f"p{i}"]
        if not info or info["isPrivate"] or not info["primaryLanguage"]:
            print(f"::warning::Keeping last public details for {slug}")
            continue
        canonical = info["nameWithOwner"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", canonical):
            raise ValueError("Invalid repository path")
        path = ASSETS / (slug + ".svg")
        card = path.read_text(encoding="utf-8")
        stat = re.search(r'(<text x="39" y="174"[^>]*>)([^<]+)(</text>)', card)
        if not stat:
            print(f"::warning::No language label on {slug}")
            continue
        language = info["primaryLanguage"]["name"]
        count = info["languages"]["totalCount"]
        label = f"{escape(language)} · {count} language" + ("" if count == 1 else "s")
        card = card[:stat.start(2)] + label + card[stat.end(2):]
        color = DOTS.get(language, "#c6a3ff")
        card = re.sub(r'(<text x="20" y="174"[^>]*fill=")[^"]+(")', rf'\g<1>{color}\g<2>', card)
        new_owner = canonical.split("/")[0]
        card = card.replace(f">{owner}</text>", f">{new_owner}</text>")
        updates[path] = card
        md = md.replace(f'href="https://github.com/{owner}/{repo}"', f'href="https://github.com/{canonical}"')
        md = re.sub(rf'<img src="assets/gold/{re.escape(slug)}\.svg"[^>]+>',
                    lambda m: m[0].replace(stat[2], label), md)
    for svg in updates.values():
        ElementTree.fromstring(svg)
    updates[README] = md
    return updates


if __name__ == "__main__":
    md = README.read_text(encoding="utf-8")
    projects = LINK.findall(md)
    updates = refresh(md, projects, fetch(projects))
    for path, content in updates.items():
        if path.read_text(encoding="utf-8") != content:
            path.write_text(content, encoding="utf-8")
            print(f"Updated {path}")
    print(f"Checked contribution history and {len(projects)} linked projects.")
