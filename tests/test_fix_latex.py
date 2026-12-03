import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "fix-manuskript-latex.py"


def run_fix(tex: str, tmp_path: Path) -> str:
    book = tmp_path / "book.tex"
    book.write_text(tex, encoding="utf-8")
    subprocess.run(
        [sys.executable, str(SCRIPT), str(book)],
        check=True,
        capture_output=True,
    )
    return book.read_text(encoding="utf-8")


def test_inserts_graphicx_and_setkeys_when_absent(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{memoir}\n\\usepackage[utf8]{inputenc}\n"
        "\\begin{document}\nhi\n\\end{document}\n"
    )
    fixed = run_fix(tex, tmp_path)
    assert "\\usepackage{graphicx}\n" in fixed
    assert (
        "\\setkeys{Gin}{width=\\linewidth,height=0.8\\textheight,keepaspectratio}"
        in fixed
    )
    assert fixed.index("\\setkeys{Gin}") < fixed.index("\\begin{document}")


def test_setkeys_goes_after_existing_graphicx(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{memoir}\n\\usepackage{graphicx}\n"
        "\\begin{document}\nhi\n\\end{document}\n"
    )
    fixed = run_fix(tex, tmp_path)
    assert fixed.count("\\usepackage{graphicx}") == 1
    assert "\\usepackage{graphicx}\n\\setkeys{Gin}" in fixed


def test_fixer_is_idempotent(tmp_path: Path) -> None:
    tex = "\\documentclass{memoir}\n\\begin{document}\nhi\n\\end{document}\n"
    once = run_fix(tex, tmp_path)
    twice = run_fix(once, tmp_path)
    assert twice.count("\\setkeys{Gin}") == 1


def test_combining_acute_becomes_latex_accent(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{memoir}\n\\begin{document}\n"
        "Птица\u0301, братья\u0301\n"
        "\\end{document}\n"
    )
    fixed = run_fix(tex, tmp_path)
    assert "Птиц\\'{а}" in fixed
    assert "брать\\'{я}" in fixed
    assert "\u0301" not in fixed


def test_figures_get_here_placement_and_barriers(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{memoir}\n\\usepackage{graphicx}\n"
        "\\begin{document}\n"
        "\\chapter{One}\n"
        "\\section{First}\n"
        "\\begin{figure}\n\\includegraphics{x.jpg}\n\\end{figure}\n"
        "\\section{Second}\nhi\n"
        "\\end{document}\n"
    )
    fixed = run_fix(tex, tmp_path)
    assert "\\usepackage{placeins}\n" in fixed
    assert "\\begin{figure}[htbp]" in fixed
    assert "\\FloatBarrier\n\\chapter{One}" in fixed
    assert "\\FloatBarrier\n\\section{First}" in fixed
    assert "\\clearpage\n\\section{Second}" in fixed


def test_figure_placement_is_idempotent(tmp_path: Path) -> None:
    tex = (
        "\\documentclass{memoir}\n"
        "\\begin{document}\n"
        "\\section{First}\n"
        "\\begin{figure}\n\\includegraphics{x.jpg}\n\\end{figure}\n"
        "\\end{document}\n"
    )
    once = run_fix(tex, tmp_path)
    twice = run_fix(once, tmp_path)
    assert twice == once
    assert twice.count("\\clearpage") == 1
    assert "[htbp][htbp]" not in twice


def test_almost_fitting_photos_may_shrink(tmp_path: Path) -> None:
    # pandoc 3.x on a laptop wraps images in \pandocbounded, the older one on CI does not
    new = (
        "\\begin{figure}\n\\centering\n"
        "\\pandocbounded{\\includegraphics[keepaspectratio,alt={Наш\n"
        "класс}]{Photos/Gorki.jpg}}\n\\caption{Наш класс}\n\\end{figure}\n"
    )
    old = (
        "\\begin{figure}\n\\centering\n\\includegraphics{Photos/Army.jpg}\n"
        "\\caption{В снегу}\n\\end{figure}\n"
    )
    tex = (
        "\\documentclass{memoir}\n\\usepackage{graphicx}\n\\begin{document}\n"
        + new + old + "\\end{document}\n"
    )

    fixed = run_fix(tex, tmp_path)

    assert "\\usepackage{float}" in fixed
    assert fixed.index("\\def\\fitphoto") < fixed.index("\\begin{document}")
    assert fixed.count("\\fitphoto{Photos/") == 2
    for path in ("Photos/Gorki.jpg", "Photos/Army.jpg"):
        assert f"\\includegraphics[width=\\linewidth,height=\\fitroom,keepaspectratio]{{{path}}}" in fixed
    # the untouched float stays as the fallback
    assert fixed.count("\\begin{figure}[htbp]") == 2
    assert fixed.count("\\begin{figure}[H]") == 2
    assert run_fix(fixed, tmp_path) == fixed


def test_every_chapter_of_the_book_starts_on_a_new_page(tmp_path: Path) -> None:
    # pandoc: parts of the book are \chapter, the chapters inside them are \section
    tex = (
        "\\documentclass{memoir}\n\\begin{document}\n"
        "\\chapter{Начало}\\label{a}\n\n"
        "\\section{Первая\nглава}\\label{b}\n\nтекст\n\n"
        "\\section{Вторая}\\label{c}\n\n\\subsection{Подзаголовок}\n\nтекст\n"
        "\\end{document}\n"
    )

    fixed = run_fix(tex, tmp_path)

    assert "\\clearpage\n\\section{Вторая}" in fixed
    # the title of a part stays on one page with its first chapter
    assert "\\FloatBarrier\n\\section{Первая" in fixed
    assert fixed.count("\\clearpage") == 1
    assert run_fix(fixed, tmp_path) == fixed
