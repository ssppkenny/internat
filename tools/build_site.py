#!/usr/bin/env python3
"""Convert the Manuskript project in internat/outline/ into an mdBook source tree."""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTLINE_DIR = REPO_ROOT / "internat" / "outline"
SITE_SRC = REPO_ROOT / "site" / "src"
BUILD_DIR = REPO_ROOT / "build"
PHOTOS_DIR = REPO_ROOT / "Photos"
VERSION_FILE = REPO_ROOT / "VERSION"
UPDATES_FILE = REPO_ROOT / "site" / "updates.json"
UPDATES_PAGE = "chto-novogo.md"
UPDATES_WINDOW = timedelta(weeks=3)
UPDATES_MINIMUM = 3

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya", "№": "",
}

IMG_RE = re.compile(r"\]\((?:\./)?Photos/([^)\s]+)\)")

VERSE_RE = re.compile(r"^\\begin\{verse\}\n(.*?)\n\\end\{verse\}$", re.M | re.S)
STANDALONE_IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\((\.\./Photos/[^)\s]+)\)$", re.M)
MATH_REF_PREFIX = "build/math"
MATH_DPI = 600
DISPLAY_MATH_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\$)")

SEARCH_VERSE_OPEN_RE = re.compile(r"^\\begin\{verse\}\s*$", re.M)
SEARCH_VERSE_CLOSE_RE = re.compile(r"^\\end\{verse\}\s*$", re.M)
SEARCH_VERSE_BREAK_RE = re.compile(r"\\\\\s*$", re.M)
SEARCH_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
SEARCH_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
SEARCH_HTML_RE = re.compile(r"<[^>]+>")
SEARCH_HEADING_RE = re.compile(r"^#{1,6}\s*", re.M)
SEARCH_QUOTE_RE = re.compile(r"^>\s?", re.M)
SEARCH_EMPHASIS_RE = re.compile(r"(\*\*|\*|__|_)")


def leading_int(name: str) -> int | None:
    match = re.match(r"^(\d+)", name)
    return int(match.group(1)) if match else None


def parse_title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("title:"):
            title = line.split(":", 1)[1].strip()
            if not title:
                raise ValueError(f"{path}: no title: line")
            return title
    raise ValueError(f"{path}: no title: line")


def is_compiled(path: Path) -> bool:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("compile:"):
            value = line.split(":", 1)[1].strip()
            return value not in {"", "0"}
        if line and not re.match(r"^[A-Za-z]+:", line):
            break
    return True


def strip_front_matter(text: str) -> str:
    lines = text.splitlines()
    index = 0
    while index < len(lines) and re.match(r"^[A-Za-z]+:", lines[index]):
        index += 1
    if index:
        while index < len(lines) and not lines[index].strip():
            index += 1
    return "\n".join(lines[index:]).strip()


def plain_text(markdown: str) -> str:
    """Strip Markdown and LaTeX markup so the search index contains readable text."""
    text = SEARCH_VERSE_OPEN_RE.sub("", markdown)
    text = SEARCH_VERSE_CLOSE_RE.sub("", text)
    text = SEARCH_VERSE_BREAK_RE.sub(" ", text)
    text = SEARCH_IMAGE_RE.sub(r"\1", text)
    text = SEARCH_LINK_RE.sub(r"\1", text)
    text = SEARCH_HTML_RE.sub(" ", text)
    text = SEARCH_HEADING_RE.sub("", text)
    text = SEARCH_QUOTE_RE.sub("", text)
    text = SEARCH_EMPHASIS_RE.sub("", text)
    text = text.replace("$", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def slugify(title: str) -> str:
    transliterated = "".join(TRANSLIT.get(char, char) for char in title.lower())
    slug = re.sub(r"[^a-z0-9]+", "-", transliterated).strip("-")
    return slug or "chapter"


def read_version() -> str:
    if not VERSION_FILE.is_file():
        raise ValueError(f"{VERSION_FILE}: missing version file")
    return VERSION_FILE.read_text(encoding="utf-8").strip()


MONTHS_RU = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def format_date_ru(d: date) -> str:
    return f"{d.day} {MONTHS_RU[d.month - 1]} {d.year}"


def load_updates(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON list")
    updates: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError(f"{path}: each update must be an object")
        missing = [key for key in ("date", "chapter", "note") if key not in item]
        if missing:
            raise ValueError(f"{path}: update is missing {', '.join(missing)}")
        date.fromisoformat(item["date"])
        updates.append(
            {
                "date": str(item["date"]),
                "chapter": str(item["chapter"]),
                "note": str(item["note"]),
            }
        )
    updates.sort(key=lambda item: item["date"], reverse=True)
    return updates


def render_updates_page(
    updates: list[dict[str, str]], chapter_links: dict[str, str]
) -> str:
    lines = [
        "# Что нового",
        "",
        "Обновления книги за последние три недели — новые сверху. Тем, кто заглядывает впервые, лучше читать книгу целиком.",
        "",
    ]
    if not updates:
        lines.append("Пока обновлений нет.")
        return "\n".join(lines) + "\n"

    # Counted from the newest update, so the page never ends up empty after a pause.
    newest = date.fromisoformat(updates[0]["date"])
    recent = [
        item
        for index, item in enumerate(updates)
        if index < UPDATES_MINIMUM
        or newest - date.fromisoformat(item["date"]) < UPDATES_WINDOW
    ]
    # Read by theme/custom.js: after a month of silence only the latest ones stay.
    lines += [
        f'<div id="updates-newest" data-date="{newest.isoformat()}"></div>',
        "",
    ]

    current_date = ""
    for item in recent:
        if item["date"] != current_date:
            current_date = item["date"]
            if lines[-1] != "":
                lines.append("")
            lines += [
                f"## {format_date_ru(date.fromisoformat(current_date))}",
                "",
            ]
        link = chapter_links.get(item["chapter"])
        if link:
            lines.append(f"- **[{item['chapter']}]({link})** — {item['note']}")
        else:
            lines.append(f"- **{item['chapter']}** — {item['note']}")
    return "\n".join(lines) + "\n"


def validate_images(body: str, chapter_path: Path, photos_dir: Path) -> None:
    for match in IMG_RE.finditer(body):
        rel = match.group(1)
        if not (photos_dir / rel).is_file():
            raise ValueError(f"{chapter_path}: missing image Photos/{rel}")


def rewrite_image_refs(body: str) -> str:
    return IMG_RE.sub(r"](../Photos/\1)", body)


def convert_verse_blocks(body: str) -> str:
    def render(match: re.Match[str]) -> str:
        source_lines = match.group(1).splitlines()
        lines = []
        for position, line in enumerate(source_lines):
            if position == len(source_lines) - 1:
                line = line.rstrip("\\")
            elif line.endswith("\\\\"):
                line = line[:-2] + "\\"
            indent = re.match(r"[ \t]*", line).group(0)
            spaces = "".join(
                "&nbsp;" * 4 if char == "\t" else "&nbsp;" for char in indent
            )
            lines.append(f"> {spaces}{line[len(indent):]}")
        return "\n".join(lines)

    return VERSE_RE.sub(render, body)


def convert_verse_emphasis(body: str) -> str:
    def render(match: re.Match[str]) -> str:
        text = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", match.group(1))
        text = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"\\emph{\1}", text)
        return f"\\begin{{verse}}\n{text}\n\\end{{verse}}"

    return VERSE_RE.sub(render, body)


def render_image_figures(body: str) -> str:
    def render(match: re.Match[str]) -> str:
        alt = html.escape(match.group(1), quote=True)
        return (
            "<figure>\n"
            f'<img src="{match.group(2)}" alt="{alt}">\n'
            f"<figcaption>{alt}</figcaption>\n"
            "</figure>"
        )

    return STANDALONE_IMAGE_RE.sub(render, body)


def render_math_png(expr: str, display: bool, out_dir: Path) -> Path:
    digest = hashlib.sha1(f"{int(display)}:{expr}".encode("utf-8")).hexdigest()[:12]
    out_path = out_dir / f"eq-{digest}.png"
    if out_path.is_file():
        return out_path

    body = f"$\\displaystyle {expr}$" if display else f"${expr}$"
    document = (
        "\\documentclass[border=1pt]{standalone}\n"
        "\\begin{document}\n"
        f"{body}\n"
        "\\end{document}\n"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        (tmp_dir / "formula.tex").write_text(document, encoding="utf-8")
        commands = [
            ["latex", "-interaction=nonstopmode", "-halt-on-error", "formula.tex"],
            [
                "dvipng",
                "-T",
                "tight",
                "-D",
                str(MATH_DPI),
                "-bg",
                "Transparent",
                "-o",
                str(out_path.resolve()),
                "formula.dvi",
            ],
        ]
        for command in commands:
            try:
                result = subprocess.run(
                    command, cwd=tmp_dir, capture_output=True, text=True
                )
            except FileNotFoundError as error:
                raise ValueError(
                    f"math render failed for {expr!r}: {command[0]} not found"
                ) from error
            if result.returncode != 0:
                tail = "\n".join((result.stdout + result.stderr).splitlines()[-5:])
                raise ValueError(f"math render failed for {expr!r}: {tail}")
    if not out_path.is_file():
        raise ValueError(f"math render failed for {expr!r}: no PNG produced")
    return out_path


def _png_width(path: Path) -> int:
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"invalid PNG: {path}")
    return int.from_bytes(data[16:20], "big")


def replace_math(body: str, math_dir: Path) -> str:
    def render_display(match: re.Match[str]) -> str:
        path = render_math_png(match.group(1).strip(), True, math_dir)
        width = round(_png_width(path) * 72 / MATH_DPI, 2)
        return f"![]({MATH_REF_PREFIX}/{path.name}){{width={width}pt}}"

    def render_inline(match: re.Match[str]) -> str:
        path = render_math_png(match.group(1), False, math_dir)
        width = round(_png_width(path) * 72 / MATH_DPI, 2)
        return f"![]({MATH_REF_PREFIX}/{path.name}){{width={width}pt}}"

    body = DISPLAY_MATH_RE.sub(render_display, body)
    return INLINE_MATH_RE.sub(render_inline, body)


def find_parts(outline_dir: Path) -> list[tuple[int, Path]]:
    parts = []
    for child in outline_dir.iterdir():
        number = leading_int(child.name)
        if child.is_dir() and number is not None:
            parts.append((number, child))
    return sorted(parts)


def find_chapters(part_dir: Path) -> list[tuple[int, Path]]:
    chapters = []
    for child in part_dir.glob("*.md"):
        number = leading_int(child.name)
        if number is not None and is_compiled(child):
            chapters.append((number, child))
    return sorted(chapters)


def find_front_texts(outline_dir: Path) -> list[tuple[int, Path]]:
    return find_chapters(outline_dir)


def prepare_body(
    body: str, source_path: Path, photos_dir: Path, math_dir: Path
) -> tuple[str, str, str]:
    validate_images(body, source_path, photos_dir)
    raw_body = convert_verse_emphasis(body)
    verse_body = convert_verse_blocks(body)
    epub_body = replace_math(verse_body, math_dir)
    site_body = render_image_figures(rewrite_image_refs(verse_body))
    return site_body, epub_body, raw_body


def build(
    outline_dir: Path = OUTLINE_DIR,
    site_src: Path = SITE_SRC,
    build_dir: Path = BUILD_DIR,
    photos_dir: Path = PHOTOS_DIR,
    updates_file: Path = UPDATES_FILE,
    version: str | None = None,
    last_changed: date | None = None,
) -> None:
    if version is None:
        version = read_version()
    if last_changed is None:
        last_changed = date.today()
    if not outline_dir.is_dir():
        raise ValueError(f"{outline_dir}: not a directory")

    if site_src.exists():
        shutil.rmtree(site_src)
    site_src.mkdir(parents=True)
    build_dir.mkdir(parents=True, exist_ok=True)
    if photos_dir.is_dir():
        shutil.copytree(photos_dir, site_src / "Photos")

    summary_lines = ["# Summary", "", "[Принцип Дирихле](README.md)", ""]
    book_lines: list[str] = []
    raw_book_lines: list[str] = []
    chapter_count = 0
    chapter_links: dict[str, str] = {}
    search_entries: list[dict[str, str]] = []

    used_front_slugs: set[str] = set()
    for _, front_path in find_front_texts(outline_dir):
        front_title = parse_title(front_path)
        body = strip_front_matter(front_path.read_text(encoding="utf-8"))
        if not body:
            print(f"warning: {front_path}: empty chapter body, skipping")
            continue

        site_body, epub_body, raw_body = prepare_body(
            body, front_path, photos_dir, build_dir / "math"
        )

        slug = slugify(front_title)
        candidate = slug
        suffix = 2
        while candidate in used_front_slugs:
            candidate = f"{slug}-{suffix}"
            suffix += 1
        used_front_slugs.add(candidate)

        (site_src / f"{candidate}.md").write_text(
            f"# {front_title}\n\n{site_body}\n", encoding="utf-8"
        )
        summary_lines.append(f"- [{front_title}]({candidate}.md)")
        chapter_links[front_title] = f"{candidate}.md"
        search_entries.append(
            {
                "title": front_title,
                "url": f"{candidate}.html",
                "text": plain_text(body),
            }
        )
        book_lines += [f"# {front_title}", "", epub_body, ""]
        raw_book_lines += [f"# {front_title} {{-}}", "", raw_body, ""]
        chapter_count += 1

    if used_front_slugs:
        summary_lines.append("")

    parts = find_parts(outline_dir)
    for part_index, (_, part_dir) in enumerate(parts, start=1):
        part_title = parse_title(part_dir / "folder.txt")
        part_slug = f"part{part_index}"
        (site_src / part_slug).mkdir(parents=True, exist_ok=True)

        summary_lines += [f"# {part_title}", ""]
        book_lines += [f"# {part_title}", ""]
        raw_book_lines += [f"# {part_title}", ""]

        used_slugs: set[str] = set()
        for _, chapter_path in find_chapters(part_dir):
            chapter_title = parse_title(chapter_path)
            body = strip_front_matter(chapter_path.read_text(encoding="utf-8"))
            if not body:
                print(f"warning: {chapter_path}: empty chapter body, skipping")
                continue

            site_body, epub_body, raw_body = prepare_body(
                body, chapter_path, photos_dir, build_dir / "math"
            )

            slug = slugify(chapter_title)
            candidate = slug
            suffix = 2
            while candidate in used_slugs:
                candidate = f"{slug}-{suffix}"
                suffix += 1
            used_slugs.add(candidate)

            if chapter_title == "День рождения интерната":
                site_body = site_body.replace(
                    "Полный текст — в приложении.",
                    "[Полный текст — в приложении]"
                    "(../part6/prilozhenie-kak-neprosto-pro-fmsh-18.md)",
                )

            (site_src / part_slug / f"{candidate}.md").write_text(
                f"# {chapter_title}\n\n{site_body}\n",
                encoding="utf-8",
            )
            summary_lines.append(f"- [{chapter_title}]({part_slug}/{candidate}.md)")
            chapter_links[chapter_title] = f"{part_slug}/{candidate}.md"
            search_entries.append(
                {
                    "title": chapter_title,
                    "url": f"{part_slug}/{candidate}.html",
                    "text": plain_text(body),
                }
            )
            book_lines += [f"## {chapter_title}", "", epub_body, ""]
            raw_book_lines += [f"## {chapter_title}", "", raw_body, ""]
            chapter_count += 1

        summary_lines.append("")

    updates = load_updates(updates_file)
    (site_src / UPDATES_PAGE).write_text(
        render_updates_page(updates, chapter_links), encoding="utf-8"
    )
    summary_lines.insert(4, f"- [Что нового]({UPDATES_PAGE})")

    (site_src / "SUMMARY.md").write_text("\n".join(summary_lines), encoding="utf-8")
    (site_src / "README.md").write_text(
        "![Обложка](Photos/Omslag.jpg)\n\n"
        "# Принцип Дирихле\n\n"
        "<p class=\"book-subtitle\">Записки из общего дома</p>\n\n"
        "**Сергей Михно**\n\n"
        f"Версия {version}\n\n"
        f"Обновлено {format_date_ru(last_changed)}\n\n"
        "Воспоминания о годах учёбы в ФМШ №18 при МГУ.\n\n"
        "- [Скачать PDF](internat.pdf)\n"
        "- [Скачать EPUB](internat.epub)\n\n"
        "---\n\n"
        "*Все фотографии и кадры из видео публикуются как часть воспоминаний. "
        "Если вы изображены на снимке и не хотите, чтобы он был опубликован, "
        "добавьте комментарий в соответствующей главе — комментарии работают "
        "через мой сервис [comments.spkenny.ru](https://comments.spkenny.ru). "
        "Я уберу фотографию по первой просьбе.*\n",
        encoding="utf-8",
    )
    (build_dir / "book.md").write_text("\n".join(book_lines), encoding="utf-8")
    (build_dir / "book-raw.md").write_text("\n".join(raw_book_lines), encoding="utf-8")

    search_json = json.dumps(search_entries, ensure_ascii=False, separators=(",", ":"))
    search_json = search_json.replace("<", "\\u003c")
    search_json = search_json.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (site_src / "search-data.js").write_text(
        f"window.bookSearchData = {search_json};\n", encoding="utf-8"
    )

    print(f"Wrote {chapter_count} chapters to {site_src}")


def main() -> int:
    try:
        build()
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
