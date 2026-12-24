"""Refresh the papers and review counts in index.html from the public ORCID record.

Papers already on the page keep their hand-written entry. New ones are added after them.
Nothing is written if ORCID is unavailable or returns less than expected.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

ORCID = "0009-0004-1792-889X"
API = f"https://pub.orcid.org/v3.0/{ORCID}/"
PAGE = Path(__file__).resolve().parent.parent / "index.html"
PAPER_TYPES = {"conference-paper", "journal-article", "book-chapter"}
JOURNALS = {
    "1939-1374": "IEEE Transactions on Services Computing",
    "1557-7341": "ACM Computing Surveys",
    "2352-3409": "Data in Brief",
    "0976-4348": "International Journal of System Assurance Engineering and Management",
    "2215-0161": "MethodsX",
    "2169-3536": "IEEE Access",
    "2168-7161": "IEEE Transactions on Cloud Computing",
}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def get(url):
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "profile-site"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def value(node):
    return node["value"] if node else ""


def journal_name(issn, fetch):
    if issn in JOURNALS:
        return JOURNALS[issn]
    return html.unescape(fetch(f"https://api.crossref.org/journals/{issn}")["message"]["title"])


def read_reviews(fetch):
    counts = {}
    for group in fetch(API + "peer-reviews")["group"]:
        group_id = group["external-ids"]["external-id"][0]["external-id-value"]
        if not group_id.startswith("issn:"):
            print(f"Skipped review group {group_id}: not a journal")
            continue
        name = journal_name(group_id.removeprefix("issn:"), fetch)
        total = sum(len(item["peer-review-summary"]) for item in group["peer-review-group"])
        counts[name] = counts.get(name, 0) + total
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def read_papers(fetch):
    papers = []
    for group in fetch(API + "works")["group"]:
        work = group["work-summary"][0]
        doi = next(
            (
                e["external-id-value"]
                for e in work["external-ids"]["external-id"]
                if e["external-id-type"] == "doi" and e["external-id-relationship"] == "self"
            ),
            None,
        )
        if work["type"] in PAPER_TYPES and doi:
            papers.append((re.sub(r"^https?://(dx\.)?doi\.org/", "", doi), work))
    return papers


def author(name):
    if "," in name:
        family, given = (part.strip() for part in name.split(",", 1))
        name = f"{given} {family}"
    text = html.escape(name)
    return f"<strong>{text}</strong>" if "Bhogavalli" in name else text


def paper_entry(doi, work, fetch):
    detail = fetch(f"{API}work/{work['put-code']}")
    people = (detail.get("contributors") or {}).get("contributor") or []
    authors = ", ".join(author(value(p["credit-name"])) for p in people if p["credit-name"])
    year = value((work["publication-date"] or {}).get("year"))
    venue = ", ".join(part for part in (value(work["journal-title"]), year) if part)
    lines = [
        f'    <article><h3><a href="https://doi.org/{html.escape(doi)}">'
        f'{html.escape(work["title"]["title"]["value"])}</a></h3>'
    ]
    if authors:
        lines.append(f'      <p class="small">{authors}</p>')
    lines.append(f'      <p class="small soft">{html.escape(venue)}</p></article>')
    return "\n".join(lines)


def section(page, name):
    return re.search(f"<!--{name}-->(.*?)<!--/{name}-->", page, re.S).group(1)


def fill(page, name, text):
    pattern = f"(<!--{name}-->).*?(<!--/{name}-->)"
    page, found = re.subn(pattern, lambda m: m[1] + text + m[2], page, flags=re.S)
    if found != 1:
        raise ValueError(f"Expected one '{name}' section, found {found}")
    return page


def refresh(page, today, fetch=get):
    reviews = read_reviews(fetch)
    papers = read_papers(fetch)
    total = sum(count for _, count in reviews)
    if total < int(section(page, "reviews")) or len(papers) < int(section(page, "papers")):
        raise ValueError("ORCID lists fewer papers or reviews than the page. Check the record.")

    page = fill(page, "new-papers", "")
    known = page.lower()
    new = [paper_entry(d, w, fetch) for d, w in papers if f"doi.org/{html.escape(d)}\"".lower() not in known]
    top = reviews[0][1]
    bars = "\n".join(
        f'    <li>{html.escape(name)}<b>{count}</b><i style="width:{count * 100 / top:.0f}%"></i></li>'
        for name, count in reviews
    )
    number = NUMBERS[len(reviews)] if len(reviews) < len(NUMBERS) else str(len(reviews))
    page = fill(page, "new-papers", "\n" + "\n".join(new) + "\n    " if new else "")
    page = fill(page, "papers", str(len(papers)))
    page = fill(page, "reviews", str(total))
    page = fill(page, "journals", f"{number} journal{'s' if len(reviews) != 1 else ''}")
    page = fill(page, "asof", f"{today:%B %Y}")
    return fill(page, "bars", "\n" + bars + "\n")


def main():
    before = PAGE.read_text(encoding="utf-8")
    after = refresh(before, date.today())
    if after == before:
        print("No changes")
        return
    PAGE.write_text(after, encoding="utf-8")
    print("Page updated")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as error:
        sys.exit(f"Page left as it was: {error}")
