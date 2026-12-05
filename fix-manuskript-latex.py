#!/usr/bin/env python3
"""Post-process a Manuskript/Pandoc LaTeX export so it compiles with pdflatex."""

import re
import sys
from pathlib import Path


# A photo that almost fits the rest of a page is shrunk and kept there, so that
# it is not pushed onto the page where the next chapter starts.
SMALLEST_PHOTO_SCALE = "0.7"

# Photos that are printed smaller in the PDF, as a share of the text height.
PHOTO_HEIGHTS = {
    "Photos/ArmyFirstDays.jpg": "0.38",
    "Photos/Army.jpg": "0.38",
}

FIT_PHOTO_MACRO = r"""\newsavebox{\fitbox}
\newdimen\fitfull
\newdimen\fitroom
\long\def\fitphoto#1#2#3{\par
\sbox{\fitbox}{\includegraphics[width=\linewidth,height=0.8\textheight,keepaspectratio]{#1}}%
\fitfull=\ht\fitbox
% five lines are left for the caption and the space around the photo
\fitroom=\dimexpr\pagegoal-\pagetotal-5\baselineskip\relax
\def\fitnext{#3}%
\ifdim\pagegoal<\maxdimen \ifdim\fitroom<\fitfull \ifdim\fitroom>SCALE\fitfull
\def\fitnext{#2}%
\fi\fi\fi
\fitnext}
""".replace("SCALE", SMALLEST_PHOTO_SCALE)

FIGURE = re.compile(
    r"\\begin\{figure\}\[htbp\]\n\\centering\n"
    r"(?:\\pandocbounded\{)?"
    r"\\includegraphics(?:\[(?:[^\]{}]|\{[^{}]*\})*\])?\{(?P<path>[^{}]*)\}\}?\n"
    r"(?P<rest>.*?)\\end\{figure\}",
    re.S,
)


def _fit_figure(match: re.Match[str]) -> str:
    path, rest = match["path"], match["rest"]
    if path in PHOTO_HEIGHTS:
        return (
            "\\begin{figure}[htbp]\n\\centering\n"
            f"\\includegraphics[width=\\linewidth,height={PHOTO_HEIGHTS[path]}"
            f"\\textheight,keepaspectratio]{{{path}}}\n{rest}\\end{{figure}}"
        )
    shrunk = (
        "\\begin{figure}[H]\n\\centering\n"
        "\\includegraphics[width=\\linewidth,height=\\fitroom,keepaspectratio]"
        f"{{{path}}}\n{rest}\\end{{figure}}"
    )
    return f"\\fitphoto{{{path}}}{{{shrunk}}}{{{match[0]}}}"


def fit_photos(tex: str) -> str:
    if "\\def\\fitphoto" in tex:
        return tex
    tex, count = FIGURE.subn(_fit_figure, tex)
    if not count:
        return tex
    return tex.replace(
        "\\begin{document}",
        "\\usepackage{float}\n" + FIT_PHOTO_MACRO + "\\begin{document}",
        1,
    )


def new_page_for_each_chapter(tex: str) -> str:
    r"""Start every chapter of the book (a LaTeX section) on a new page.

    The first one after a part title stays under that title. \clearpage also
    puts out waiting photos, so none can share a page with the next chapter.
    """
    pieces = re.split(r"\\FloatBarrier\n(?=\\section\{)", tex)
    result = pieces[0]
    for piece in pieces[1:]:
        part_title_only = re.search(
            r"\\chapter\{(?:[^{}]|\{[^{}]*\})*\}(?:\\label\{[^{}]*\})?\s*$", result
        )
        result += ("\\FloatBarrier\n" if part_title_only else "\\clearpage\n") + piece
    return result


# A subheading inside a chapter: a paragraph that is bold italic as a whole.
SUBHEADING = re.compile(
    r"(?<=\n\n)(?=\\textbf\{\\emph\{(?:[^{}]|\{[^{}]*\})*\}\}\n\n)"
)


def keep_photos_before_subheadings(tex: str) -> str:
    return SUBHEADING.sub(lambda _: "\\FloatBarrier\n", tex)


def fix(tex: str) -> str:
    tex = tex.replace(r"\usepackage[T1]{fontenc}", r"\usepackage[T2A]{fontenc}")

    if r"\usepackage[russian]{babel}" not in tex:
        tex = tex.replace(
            r"\usepackage[utf8]{inputenc}",
            "\\usepackage[utf8]{inputenc}\n\\usepackage[russian]{babel}",
            1,
        )

    if r"\renewcommand{\rmdefault}{cmr}" not in tex:
        tex = tex.replace(
            r"\usepackage{lmodern}",
            "\\usepackage{lmodern}\n"
            "\\renewcommand{\\rmdefault}{cmr}\n"
            "\\renewcommand{\\sfdefault}{cmss}\n"
            "\\renewcommand{\\ttdefault}{cmtt}",
            1,
        )

    if "openany" not in tex:
        m = re.search(r"\\documentclass\[([^\]]*)\]\{memoir\}", tex)
        if m:
            tex = tex.replace(
                m.group(0), "\\documentclass[" + m.group(1) + ",openany]{memoir}", 1
            )
        else:
            tex = tex.replace(
                r"\documentclass{memoir}", r"\documentclass[openany]{memoir}", 1
            )

    tex = re.sub(r"\\setstretch\{([^}]*)\}", r"\\linespread{\1}\\selectfont", tex)

    # T2A has no definitions for combining accents; turn the ones we use
    # into classic LaTeX accent commands so they survive the PDF export.
    def _accent(match: re.Match[str]) -> str:
        base, mark = match.group(1), match.group(2)
        commands = {
            "\u0300": "`",
            "\u0301": "'",
            "\u0302": "^",
            "\u0303": "~",
            "\u0308": '"',
            "\u0306": "u",
            "\u0307": ".",
            "\u030c": "v",
        }
        command = commands.get(mark)
        return f"\\{command}{{{base}}}" if command else base

    tex = re.sub(r"(.)([\u0300-\u036f])", _accent, tex)

    gin_keys = (
        r"\setkeys{Gin}{width=\linewidth,height=0.8\textheight,keepaspectratio}"
    )
    if gin_keys not in tex:
        if r"\usepackage{graphicx}" in tex:
            tex = tex.replace(
                r"\usepackage{graphicx}",
                "\\usepackage{graphicx}\n" + gin_keys,
                1,
            )
        else:
            tex = tex.replace(
                r"\begin{document}",
                "\\usepackage{graphicx}\n" + gin_keys + "\n\\begin{document}",
                1,
            )

    if r"\usepackage{placeins}" not in tex:
        if r"\usepackage{graphicx}" in tex:
            tex = tex.replace(
                r"\usepackage{graphicx}",
                "\\usepackage{placeins}\n\\usepackage{graphicx}",
                1,
            )
        else:
            tex = tex.replace(
                r"\begin{document}",
                "\\usepackage{placeins}\n\\begin{document}",
                1,
            )

    # Let floats sit next to their text, but never drift past a heading
    tex = re.sub(r"\\begin\{figure\}(?!\[)", r"\\begin{figure}[htbp]", tex)

    if "\\FloatBarrier" not in tex and "\\clearpage\n\\section{" not in tex:
        tex = re.sub(r"(?m)^(\\(?:section|chapter)\{)", r"\\FloatBarrier\n\1", tex)

    return keep_photos_before_subheadings(
        fit_photos(new_page_for_each_chapter(tex))
    )


def main() -> None:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "book.tex")
    path.write_text(fix(path.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"fixed {path}")


if __name__ == "__main__":
    main()
