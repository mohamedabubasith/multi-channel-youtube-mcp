"""Fetch YouTube's official API docs and policies as plain text, for the docs-watch agent.

The agent itself cannot reach the internet: this script fetches only the pages listed
here, only from Google's own hosts, so a page elsewhere can never feed it instructions.

  python sources.py <out-dir>
"""

import datetime
import html.parser
import pathlib
import re
import sys
import urllib.parse
import urllib.request

HOSTS = {"developers.google.com", "support.google.com"}
PAGES = {
    "data-api-revision-history": "https://developers.google.com/youtube/v3/revision_history",
    "analytics-api-revision-history": "https://developers.google.com/youtube/analytics/revision_history",
    "developer-policies": "https://developers.google.com/youtube/terms/developer-policies",
    "api-terms-of-service": "https://developers.google.com/youtube/terms/api-services-terms-of-service",
    "required-minimum-functionality": "https://developers.google.com/youtube/terms/required-minimum-functionality",
    "quota-costs": "https://developers.google.com/youtube/v3/determine_quota_cost",
    "videos-insert": "https://developers.google.com/youtube/v3/docs/videos/insert",
}
LIMIT = 60_000  # characters per page
RECENT_DAYS = 120  # revision histories list the newest first; older entries are cut
DATE_LINE = re.compile(
    r"^(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}$"
)


class Text(html.parser.HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in {"p", "li", "h1", "h2", "h3", "h4", "tr", "br", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def text_of(url: str) -> str:
    assert urllib.parse.urlparse(url).hostname in HOSTS, url
    req = urllib.request.Request(url, headers={"User-Agent": "mcyt-docs-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        p = Text()
        p.feed(r.read().decode("utf-8", "replace"))
    lines = (" ".join(line.split()) for line in "".join(p.parts).splitlines())
    return "\n".join(line for line in lines if line)[:LIMIT]


def recent(text: str, today: datetime.date) -> str:
    """Cut a revision history at its first entry older than RECENT_DAYS."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if DATE_LINE.match(line):
            day = datetime.datetime.strptime(line, "%B %d, %Y").date()
            if (today - day).days > RECENT_DAYS:
                return "\n".join(lines[:i] + [f"(entries before {line} left out)"])
    return text


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, url in PAGES.items():
        try:
            text = text_of(url)
            if "revision" in name:
                text = recent(text, datetime.date.today())
            (out / f"{name}.txt").write_text(f"SOURCE: {url}\n\n{text}\n")
            print(f"fetched {name}")
        except Exception as e:  # one page down must not stop the rest
            print(f"could not fetch {name}: {e}", file=sys.stderr)
