"""Check navigation, manifesto files and release links in both languages."""
import hashlib
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = (
    ("README.md", "[English](README.en.md)", "관련 저장소", "참고 및 한계",
     "> **법전과 판례에 월세를 금한다.**<br>\n"
     "> 법은 읽을 수 있을 때 비로소 법이다. [선언문 전문 →](MANIFESTO.md)",
     "[선언문](MANIFESTO.md) 제4조"),
    ("README.en.md", "[한국어](README.md)", "Related Repositories", "Notes and Limitations",
     "> **Rent on Public Law Is Prohibited.**<br>\n"
     "> Law is law only when it can be read. [Read the manifesto →](MANIFESTO.en.md)",
     "Article 4 of the [manifesto](MANIFESTO.en.md)"),
)
MANIFESTOS = (
    ("MANIFESTO.md", 3300, "a59d3211c63ef0b33a9c86ae672241af2f086f80faf55c786190490da8b9e530"),
    ("MANIFESTO.en.md", 2949, "be3f286568ca975096a0bec5494a38e197dc95f1a5a4f44613f01329cd24082e"),
)
URLS = ("https://github.com/midopa-dept/oyer-lex", "https://github.com/midopa-dept/oyer-harness",
        "https://github.com/midopa-dept/oyer-bench", "https://huggingface.co/midopa-dept")


class Readme(unittest.TestCase):
    def test_manifesto_bytes_and_quoted_lines(self):
        for (name, size, digest), (_, _, _, _, quote, _) in zip(MANIFESTOS, PAGES, strict=True):
            with self.subTest(name):
                raw = (ROOT / name).read_bytes()
                self.assertEqual((len(raw), hashlib.sha256(raw).hexdigest()), (size, digest))
                lines = raw.decode("utf-8").splitlines()
                title, closing = quote.split("\n")
                self.assertEqual(lines[0], "# " + title.removeprefix("> **").removesuffix("**<br>"))
                self.assertTrue(lines[-1].startswith("**" + closing.removeprefix("> ").split(" [")[0]))

    def test_hero_quotes_and_links_the_manifesto(self):
        for name, language, _, _, quote, article in PAGES:
            with self.subTest(name):
                text = (ROOT / name).read_bytes().decode("utf-8")
                hero, body = text.split("\n## ", 1)
                bar, title, intro, block, bullets = hero.rstrip("\n").split("\n\n")
                self.assertEqual(bar, language)
                self.assertEqual(title, "# oyer-bench")
                self.assertEqual(len(intro.splitlines()), 1)
                self.assertEqual(block, quote)
                self.assertEqual([line[:2] for line in bullets.splitlines()], ["- "] * 3)
                self.assertEqual(len(re.findall(r"^# ", text, re.M)), 1)
                self.assertNotIn("\n---\n", text)
                self.assertEqual(body.count(article), 1)
                for word in ("1,637", "150", "682", "2,280", "4,749", "oyer_ox_flip_v1.jsonl", "414", "scorer.py"):
                    self.assertIn(word, body)

    def test_related_repositories(self):
        for name, _, related, notes, *_ in PAGES:
            with self.subTest(name):
                text = (ROOT / name).read_text(encoding="utf-8")
                section = text.split(f"\n## {related}\n")[1].split("\n## ")[0]
                rows = [row for row in section.splitlines() if row.startswith("| ")]
                for url in URLS:
                    self.assertTrue(any(f"]({url})" in row for row in rows), url)
                for db in ("legal_archive.public-clean.db", "law_search.sqlite", "legal_search_20270101-c.db"):
                    self.assertIn(db, section)
                self.assertEqual(re.findall(r"^## (.+)$", text, re.M)[-1], notes)

    def test_local_links_and_images(self):
        for name, *_ in PAGES:
            page = ROOT / name
            for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                with self.subTest(page=name, link=link):
                    url = urlsplit(link)
                    if url.scheme in ("https", "http"):
                        continue
                    target = ROOT / unquote(url.path) if url.path else page
                    self.assertTrue(target.is_file(), link)
                    if url.fragment:
                        headings = re.findall(r"^#{1,6} (.+)$", target.read_text(encoding="utf-8"), re.M)
                        anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                        self.assertIn(unquote(url.fragment), anchors)


if __name__ == "__main__":
    unittest.main()
