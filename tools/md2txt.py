#!/usr/bin/env python3
"""md2txt.py: a Markdown page (the subset TIPS.md uses: headings, tables,
bullet lists, paragraphs, **bold** and `code`) as plain text for the
release, wrapped at 72 columns, for readers without a Markdown viewer.

  python3 tools/md2txt.py TIPS.md release/TIPS.TXT

Public domain (Unlicense)."""
import re
import sys
import textwrap

WIDTH = 72


def inline(s):
    s = re.sub(r"\*\*(.+?)\*\*", lambda m: m.group(1).upper(), s)    # (bold: capitals)
    return re.sub(r"`(.+?)`", r"\1", s)                               # (code: as typed)


def table(rows):
    # (an ellipsis stays with its word: textwrap doesn't break at a no-break space)
    cells = [[inline(c.strip()).replace(" ...", "\xa0...") for c in r.strip().strip("|").split("|")] for r in rows]
    cells = [cells[0]] + [r for r in cells[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
    w = [max(len(r[i]) for r in cells) for i in range(len(cells[0]))]
    def height(i, n):                                    # (column i's lines at width n)
        return sum(len(textwrap.wrap(r[i], n)) for r in cells)
    while 2 + sum(w) + 3 * (len(w) - 1) > WIDTH:      # (too wide: narrow the column that wraps least)
        i = min((i for i in range(len(w)) if w[i] > 8), key=lambda i: (height(i, w[i] - 1) - height(i, w[i]), -w[i]))
        w[i] -= 1

    def lines(r):
        parts = [textwrap.wrap(c, w[i]) or [""] for i, c in enumerate(r)]
        return ["  " + "   ".join((p[k] if k < len(p) else "").ljust(w[i]) for i, p in enumerate(parts)).rstrip()
                for k in range(max(map(len, parts)))]
    out = lines(cells[0]) + ["  " + "   ".join("-" * n for n in w)] + [ln for r in cells[1:] for ln in lines(r)]
    return [ln.replace("\xa0", " ") for ln in out]


def convert(md):
    out, para, lines, i = [], [], md.splitlines(), 0

    def flush():
        if para:
            text = inline(" ".join(para))
            if para[0].startswith("- "):
                out.extend(textwrap.wrap(text[2:], WIDTH, initial_indent="- ", subsequent_indent="  "))
            else:
                out.extend(textwrap.wrap(text, WIDTH))
            para.clear()
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("#"):
            flush()
            title = inline(ln.lstrip("#").strip()).upper()
            under = "=" if ln.startswith("# ") else "-"
            while out and not out[-1]:
                out.pop()
            if out:
                out += ["", ""]
            out += [title, under * len(title), ""]
        elif ln.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            out += table(rows) + [""]
            continue
        elif not ln.strip():
            flush()
            if out and out[-1]:
                out.append("")
        elif ln.startswith("- "):
            flush()
            para.append(ln)
        else:
            para.append(ln.strip())
        i += 1
    flush()
    while out and not out[-1]:
        out.pop()
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    open(dst, "w").write(convert(open(src).read()))
