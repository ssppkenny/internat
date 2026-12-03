import json
import shutil
import struct
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.build_site import build

import tools.build_site as build_site


def write_part(path: Path, title: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "folder.txt").write_text(
        f"title:          {title}\nID:             1\ntype:           folder\n"
        f"compile:        2\ncharCount:      0\n",
        encoding="utf-8",
    )


def write_chapter(path: Path, title: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"title:          {title}\nID:             1\ntype:           md\n"
        f"compile:        2\ncharCount:      {len(body)}\n\n\n{body}\n",
        encoding="utf-8",
    )


def _write_png(path: Path, width: int) -> None:
    ihdr = struct.pack(">IIBBBBB", width, 40, 8, 6, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + struct.pack(">I", 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk + struct.pack(">I", 0) + b"IEND" + struct.pack(">I", 0)
    )


@pytest.fixture()
def outline(tmp_path: Path) -> Path:
    root = tmp_path / "outline"
    write_part(root / "0-Часть 1", "Часть 1")
    write_chapter(root / "0-Часть 1" / "0-Поступление.md", "Поступление", "Первый текст.")
    write_chapter(root / "0-Часть 1" / "1-Зима.md", "Зима в Москве", "Второй текст.")
    write_part(root / "1-Часть 2", "Часть 2")
    write_chapter(root / "1-Часть 2" / "0-Учеба.md", "Учеба", "Третий текст.")
    write_chapter(root / "1-Часть 2" / "1-Тест.md", "Тест", "Четвёртый текст.")
    write_chapter(root / "1-Часть 2" / "2-Тест.md", "Тест", "Пятый текст.")
    return root


def test_summary_parts_and_chapters_in_order(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert summary.index("# Часть 1") < summary.index("# Часть 2")
    assert "- [Поступление](part1/postuplenie.md)" in summary
    assert "- [Зима в Москве](part1/zima-v-moskve.md)" in summary
    assert "- [Учеба](part2/ucheba.md)" in summary


def test_compile_zero_chapter_is_skipped(tmp_path: Path) -> None:
    root = tmp_path / "outline"
    write_part(root / "0-Часть 1", "Часть 1")
    write_chapter(root / "0-Часть 1" / "0-Видимая.md", "Видимая", "Видимый текст.")
    hidden = root / "0-Часть 1" / "1-Скрытая.md"
    hidden.write_text(
        "title:          Скрытая\nID:             2\ntype:           md\n"
        "compile:        0\ncharCount:      13\n\n\nСкрытый текст.\n",
        encoding="utf-8",
    )
    build(root, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert "Видимая" in summary
    assert "Скрытая" not in summary
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "Видимый текст." in book
    assert "Скрытый текст." not in book


def test_front_matter_stripped(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    text = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert text == "# Поступление\n\nПервый текст.\n"
    assert "charCount" not in text


def test_duplicate_slugs_deduped(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    assert (tmp_path / "src" / "part2" / "test.md").exists()
    assert (tmp_path / "src" / "part2" / "test-2.md").exists()


def test_epub_source_concatenated(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    text = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "# Часть 1" in text
    assert "## Поступление" in text
    assert text.index("## Зима в Москве") < text.index("# Часть 2")


def test_readme_has_download_links(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    readme = (tmp_path / "src" / "README.md").read_text(encoding="utf-8")
    assert "**Сергей Михно**" in readme
    assert "Версия 0.1" in readme
    assert "[Скачать PDF](internat.pdf)" in readme
    assert "[Скачать EPUB](internat.epub)" in readme


def test_missing_title_fails(outline: Path, tmp_path: Path) -> None:
    (outline / "0-Часть 1" / "folder.txt").write_text("ID: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no title"):
        build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")


def test_empty_title_fails(outline: Path, tmp_path: Path) -> None:
    (outline / "0-Часть 1" / "folder.txt").write_text(
        "title:          \nID:             1\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="no title"):
        build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")


def test_empty_chapter_skipped(outline: Path, tmp_path: Path) -> None:
    write_chapter(outline / "1-Часть 2" / "3-Новая.md", "Новая", "")
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert "Новая" not in summary
    assert "- [Тест]" in summary
    assert not (tmp_path / "src" / "part2" / "novaya.md").exists()
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "## Новая" not in book
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "## Новая" not in raw


def test_photos_rewritten_and_copied(outline: Path, tmp_path: Path) -> None:
    photos = tmp_path / "Photos"
    photos.mkdir()
    (photos / "pic.jpg").write_bytes(b"img")
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Первый текст.\n\n![Снимок](Photos/pic.jpg)",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=photos)
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert '<img src="../Photos/pic.jpg" alt="Снимок">' in site
    assert "<figcaption>Снимок</figcaption>" in site
    assert (tmp_path / "src" / "Photos" / "pic.jpg").read_bytes() == b"img"
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "![Снимок](Photos/pic.jpg)" in book


def test_dot_slash_image_ref_rewritten(outline: Path, tmp_path: Path) -> None:
    photos = tmp_path / "Photos"
    photos.mkdir()
    (photos / "pic.jpg").write_bytes(b"img")
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "![Снимок](./Photos/pic.jpg)",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=photos)
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert '<img src="../Photos/pic.jpg" alt="Снимок">' in site


def test_missing_photo_fails(outline: Path, tmp_path: Path) -> None:
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "![Снимок](Photos/nope.jpg)",
    )
    with pytest.raises(ValueError, match="missing image Photos/nope.jpg"):
        build(
            outline,
            tmp_path / "src",
            tmp_path / "build",
            photos_dir=tmp_path / "Photos",
        )


def test_no_photos_dir_no_refs_builds(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    assert (tmp_path / "src" / "SUMMARY.md").exists()


def test_verse_block_converted_to_blockquote(outline: Path, tmp_path: Path) -> None:
    body = (
        "Проза.\n\n"
        "\\begin{verse}\n"
        "В порт,\\\\\n"
        "\tгорящий,\\\\\n"
        "\t\tкак расплавленное лето,\\\\\n"
        "разворачивался\\\\\n"
        "Нетте».\\\\\n"
        "\\end{verse}"
    )
    write_chapter(outline / "0-Часть 1" / "0-Поступление.md", "Поступление", body)
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    expected_blockquote = (
        "> В порт,\\\n"
        "> &nbsp;&nbsp;&nbsp;&nbsp;горящий,\\\n"
        "> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;как расплавленное лето,\\\n"
        "> разворачивался\\\n"
        "> Нетте»."
    )
    assert expected_blockquote + "\n" in site
    assert "\\begin{verse}" not in site
    assert "\\end{verse}" not in site
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert expected_blockquote + "\n" in book
    assert "\\begin{verse}" not in book


def test_image_rendered_as_figure_on_site(outline: Path, tmp_path: Path) -> None:
    photos = tmp_path / "Photos"
    photos.mkdir()
    (photos / "pic.jpg").write_bytes(b"img")
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Первый текст.\n\n![Снимок](Photos/pic.jpg)",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=photos)
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert "<figure>" in site
    assert '<img src="../Photos/pic.jpg" alt="Снимок">' in site
    assert "<figcaption>Снимок</figcaption>" in site
    assert "![" not in site
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "![Снимок](Photos/pic.jpg)" in book


def test_readme_has_version(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    readme = (tmp_path / "src" / "README.md").read_text(encoding="utf-8")
    assert "**Сергей Михно**\n\nВерсия 0.1\n\n" in readme


def test_missing_version_file_fails(
    outline: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build_site, "VERSION_FILE", tmp_path / "VERSION")
    with pytest.raises(ValueError, match="missing version file"):
        build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")


def test_book_raw_keeps_verse_and_photo_refs(outline: Path, tmp_path: Path) -> None:
    photos = tmp_path / "Photos"
    photos.mkdir()
    (photos / "pic.jpg").write_bytes(b"img")
    body = (
        "Проза.\n\n"
        "\\begin{verse}\n"
        "Строка.\\\\\n"
        "\\end{verse}\n\n"
        "![Снимок](Photos/pic.jpg)"
    )
    write_chapter(outline / "0-Часть 1" / "0-Поступление.md", "Поступление", body)
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=photos)
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "\\begin{verse}" in raw
    assert "\\end{verse}" in raw
    assert "Строка.\\\\" in raw
    assert "![Снимок](Photos/pic.jpg)" in raw
    assert "<figure>" not in raw
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "\\begin{verse}" not in book
    assert "> Строка." in book


def test_display_math_becomes_png_ref(
    outline: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, bool]] = []

    def fake_render(expr: str, display: bool, out_dir: Path) -> Path:
        calls.append((expr, display))
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "eq-stub.png"
        _write_png(path, 1206)
        return path

    monkeypatch.setattr(build_site, "render_math_png", fake_render)
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "До.\n\n$$ x^2 $$\n\nПосле.",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "![](build/math/eq-stub.png){width=144.72pt}" in book
    assert "$" not in book
    assert calls == [("x^2", True)]
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "$$ x^2 $$" in raw
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert "$$ x^2 $$" in site


def test_inline_math_becomes_png_ref(
    outline: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, bool]] = []

    def fake_render(expr: str, display: bool, out_dir: Path) -> Path:
        calls.append((expr, display))
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "eq-inline.png"
        _write_png(path, 600)
        return path

    monkeypatch.setattr(build_site, "render_math_png", fake_render)
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Текст $x^2$ ещё.",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "Текст ![](build/math/eq-inline.png){width=72.0pt} ещё." in book
    assert calls == [("x^2", False)]
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "Текст $x^2$ ещё." in raw
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert "Текст $x^2$ ещё." in site


def test_currency_amounts_are_not_math(
    outline: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def boom(expr: str, display: bool, out_dir: Path) -> Path:
        calls.append(expr)
        raise AssertionError(f"renderer called for {expr!r}")

    monkeypatch.setattr(build_site, "render_math_png", boom)
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Стоит $5 и $7.",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "Стоит $5 и $7." in book
    assert calls == []


def test_math_render_failure_fails_build(
    outline: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(expr: str, display: bool, out_dir: Path) -> Path:
        raise ValueError(f"math render failed for {expr!r}: boom")

    monkeypatch.setattr(build_site, "render_math_png", fail)
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "$$ x $$",
    )
    with pytest.raises(ValueError, match="math render failed"):
        build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")


def test_png_width_rejects_corrupt_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png")
    with pytest.raises(ValueError, match="invalid PNG"):
        build_site._png_width(bad)


def test_render_reports_missing_dvipng(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(command: list[str], **kwargs: object) -> SimpleNamespace:
        if command[0] == "dvipng":
            raise FileNotFoundError(command[0])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(build_site.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="dvipng not found"):
        build_site.render_math_png("x", True, tmp_path)


@pytest.mark.skipif(
    shutil.which("latex") is None or shutil.which("dvipng") is None,
    reason="latex or dvipng not installed",
)
def test_real_math_render_produces_png(outline: Path, tmp_path: Path) -> None:
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "$$ \\frac{1}{\\sqrt{n}} $$",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    pngs = sorted((tmp_path / "build" / "math").glob("*.png"))
    assert len(pngs) == 1
    assert pngs[0].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert build_site._png_width(pngs[0]) > 0
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert f"![](build/math/{pngs[0].name}){{width=" in book


def test_verse_emphasis_converted_for_pdf(outline: Path, tmp_path: Path) -> None:
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Проза **жирная**.\n\n"
        "\\begin{verse}\n"
        "**Припев:**\\\\\n"
        "*Тихо* поёт.\\\\\n"
        "\\end{verse}\n",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "\\textbf{Припев:}" in raw
    assert "\\emph{Тихо}" in raw
    assert "**Припев:**" not in raw
    assert "Проза **жирная**." in raw
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert "> **Припев:**\\" in book
    site = (tmp_path / "src" / "part1" / "postuplenie.md").read_text(encoding="utf-8")
    assert "> **Припев:**\\" in site


def test_readme_has_update_date(outline: Path, tmp_path: Path) -> None:
    build(
        outline,
        tmp_path / "src",
        tmp_path / "build",
        photos_dir=tmp_path / "Photos",
        last_changed=date(2026, 10, 5),
    )
    readme = (tmp_path / "src" / "README.md").read_text(encoding="utf-8")
    assert "Версия 0.1\n\nОбновлено 5 октября 2026\n\n" in readme


def test_readme_starts_with_frontispiece(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    readme = (tmp_path / "src" / "README.md").read_text(encoding="utf-8")
    assert readme.startswith(
        "![Обложка](Photos/Omslag.jpg)\n\n# Принцип Дирихле\n\n"
        "<p class=\"book-subtitle\">Записки из общего дома</p>\n\n"
    )


def test_book_raw_has_no_frontispiece(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert "\\includegraphics" not in raw
    assert raw.startswith("# Часть 1\n")


def test_front_text_before_parts(outline: Path, tmp_path: Path) -> None:
    write_chapter(outline / "0-Предисловие.md", "Предисловие", "Вступительное слово.")
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert summary.index("[Принцип Дирихле](README.md)") < summary.index(
        "- [Предисловие](predislovie.md)"
    )
    assert summary.index("- [Предисловие](predislovie.md)") < summary.index("# Часть 1")
    site = (tmp_path / "src" / "predislovie.md").read_text(encoding="utf-8")
    assert site.startswith("# Предисловие\n\n")
    book = (tmp_path / "build" / "book.md").read_text(encoding="utf-8")
    assert book.index("# Предисловие") < book.index("# Часть 1")
    raw = (tmp_path / "build" / "book-raw.md").read_text(encoding="utf-8")
    assert raw.startswith("# Предисловие {-}\n")


def test_front_texts_sorted_and_deduped(outline: Path, tmp_path: Path) -> None:
    write_chapter(outline / "1-Предисловие.md", "Предисловие", "Второй текст.")
    write_chapter(outline / "0-Предисловие.md", "Предисловие", "Первый текст.")
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert summary.index("- [Предисловие](predislovie.md)") < summary.index(
        "- [Предисловие](predislovie-2.md)"
    )
    first = (tmp_path / "src" / "predislovie.md").read_text(encoding="utf-8")
    second = (tmp_path / "src" / "predislovie-2.md").read_text(encoding="utf-8")
    assert "Первый текст." in first
    assert "Второй текст." in second


def test_empty_front_text_skipped(
    outline: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_chapter(outline / "0-Пусто.md", "Пусто", "")
    write_chapter(outline / "1-Предисловие.md", "Предисловие", "Вступительное слово.")
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    assert "Пусто" not in summary
    assert not (tmp_path / "src" / "pusto.md").exists()
    assert "- [Предисловие](predislovie.md)" in summary
    captured = capsys.readouterr()
    assert "0-Пусто.md: empty chapter body, skipping" in captured.out


def test_search_data_generated(outline: Path, tmp_path: Path) -> None:
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    data = (tmp_path / "src" / "search-data.js").read_text(encoding="utf-8")
    assert data.startswith("window.bookSearchData = ")
    assert "Поступление" in data
    assert "Первый текст." in data
    assert "part1/postuplenie.html" in data


def test_search_data_skips_hidden_chapter(tmp_path: Path) -> None:
    root = tmp_path / "outline"
    write_part(root / "0-Часть 1", "Часть 1")
    write_chapter(root / "0-Часть 1" / "0-Видимая.md", "Видимая", "Видимый текст.")
    hidden = root / "0-Часть 1" / "1-Скрытая.md"
    hidden.write_text(
        "title:          Скрытая\nID:             2\ntype:           md\n"
        "compile:        0\ncharCount:      13\n\n\nСкрытый текст.\n",
        encoding="utf-8",
    )
    build(root, tmp_path / "src", tmp_path / "build", photos_dir=tmp_path / "Photos")
    data = (tmp_path / "src" / "search-data.js").read_text(encoding="utf-8")
    assert "Видимый текст." in data
    assert "Скрытый текст." not in data


def test_search_data_strips_markup(outline: Path, tmp_path: Path) -> None:
    photos = tmp_path / "Photos"
    photos.mkdir()
    (photos / "pic.jpg").write_bytes(b"img")
    write_chapter(
        outline / "0-Часть 1" / "0-Поступление.md",
        "Поступление",
        "Текст с **жирным** и ![Снимок](Photos/pic.jpg).\n\n"
        "\\begin{verse}\nСтрока.\\\\\n\\end{verse}",
    )
    build(outline, tmp_path / "src", tmp_path / "build", photos_dir=photos)
    data = (tmp_path / "src" / "search-data.js").read_text(encoding="utf-8")
    assert "Текст с жирным и Снимок." in data
    assert "**жирным**" not in data
    assert "![" not in data
    assert "\\begin{verse}" not in data


def test_custom_js_mounts_russian_search() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    js = (repo_root / "site" / "theme" / "custom.js").read_text(encoding="utf-8")
    css = (repo_root / "site" / "theme" / "custom.css").read_text(encoding="utf-8")
    assert "book-search-input" in js
    assert "search-data.js" in js
    assert ".book-search" in css
    assert "#mdbook-search-toggle" in css


def test_book_toml_wires_comments_script() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    toml = (repo_root / "site" / "book.toml").read_text(encoding="utf-8")
    assert '"theme/custom.js"' in toml
    assert '"theme/count.js"' in toml
    assert (repo_root / "site" / "theme" / "custom.js").is_file()
    assert (repo_root / "site" / "theme" / "count.js").is_file()


def test_updates_page_shows_last_three_weeks(outline: Path, tmp_path: Path) -> None:
    updates_file = tmp_path / "updates.json"
    updates = [
        {"date": day, "chapter": "Учеба", "note": note}
        for day, note in [
            ("2026-12-03", "самое новое"),
            ("2026-12-01", "тоже новое"),
            ("2026-11-20", "недавнее"),
            ("2026-11-13", "на границе"),
            ("2026-11-12", "слишком старое"),
            ("2026-10-31", "очень старое"),
        ]
    ]
    updates_file.write_text(json.dumps(updates, ensure_ascii=False), encoding="utf-8")

    build(
        outline,
        tmp_path / "src",
        tmp_path / "build",
        photos_dir=tmp_path / "Photos",
        updates_file=updates_file,
    )

    summary = (tmp_path / "src" / "SUMMARY.md").read_text(encoding="utf-8")
    page = (tmp_path / "src" / "chto-novogo.md").read_text(encoding="utf-8")
    assert "- [Что нового](chto-novogo.md)" in summary
    assert page.startswith("# Что нового\n")
    assert "за последние три недели" in page
    assert page.count("- **[Учеба](part2/ucheba.md)**") == 4
    assert "самое новое" in page
    assert "на границе" in page
    assert "слишком старое" not in page
    assert "31 октября" not in page


def test_updates_page_always_keeps_three_latest(outline: Path, tmp_path: Path) -> None:
    updates_file = tmp_path / "updates.json"
    updates = [
        {"date": day, "chapter": "Учеба", "note": note}
        for day, note in [
            ("2026-12-03", "первое"),
            ("2026-10-20", "второе"),
            ("2026-10-10", "третье"),
            ("2026-10-01", "четвертое"),
        ]
    ]
    updates_file.write_text(json.dumps(updates, ensure_ascii=False), encoding="utf-8")

    build(
        outline,
        tmp_path / "src",
        tmp_path / "build",
        photos_dir=tmp_path / "Photos",
        updates_file=updates_file,
    )

    page = (tmp_path / "src" / "chto-novogo.md").read_text(encoding="utf-8")
    assert page.count("- **[Учеба](part2/ucheba.md)**") == 3
    assert "третье" in page
    assert "четвертое" not in page
    # The browser needs this date to notice a month without updates.
    assert 'id="updates-newest" data-date="2026-12-03"' in page

