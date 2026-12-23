"""Keep only what two readers of a page picture agree on, and tidy their output for comparison.

A reader that cannot make out small or blurred print tends to write plausible text that is not
on the page. A second, different reader is unlikely to make up the same words, so lines that
only one of them wrote are dropped. Measured on 11 lecture pages: made-up text
fell from 8% to 1% of words, while missed text rose from 9% to 14%.
"""
import html
import re

ARROW = re.compile(r"^\s*(?:[-*]\s+)?(.{1,60}?)\s*(-->|---|<--|->|<-|--|→|←|=>|—)\s*(.{1,60}?)\s*$")

# A Mermaid box: an id with its label right after it, A[Label] or A((Label)). No space is
# allowed before the bracket, so a note such as "C (by size and by feel)" is not taken for one.
MERMAID_NODE = re.compile(r"\b(\w+)(?:\[\[?|\(\(?|\{)\s*\"?([^\]\)\}\"]*)\"?\s*(?:\]\]?|\)\)?|\})")


def plain(text):
    """Bring model output to Markdown: drop code fences, turn HTML tables into pipe rows."""
    text = re.sub(r"^```\w*\s*$", "", text, flags=re.M)
    if re.search(r"<(table|tr|td|th|p|h\d)\b", text, re.I):
        text = re.sub(r"<tr\b[^>]*>", "\n|", text, flags=re.I)
        text = re.sub(r"<t[dh]\b[^>]*>", "|", text, flags=re.I)
        text = re.sub(r"</t[dh]>|</tr>|</?(b|i|em|strong|span|code|sup|sub|u|a)\b[^>]*>", "", text, flags=re.I)
        text = re.sub(r"<[^>]+>", "\n", text)
        text = re.sub(r"^(\|.*?)\|?\s*$", r"\1|", text, flags=re.M)
    return html.unescape(text)


def tokens(text):
    """Words and numbers, ignoring Markdown marks and case. "0.5" and "1,000" stay whole."""
    text = re.sub(r"^\s*\|?[\s:|-]+\|?\s*$", " ", text, flags=re.M)  # table separator rows
    return re.findall(r"\w+(?:[.,]\w+)*", text.casefold().replace("_", " "))


def arrows(text):
    """Split text into (lines that are not arrows, set of arrows). An arrow is (from, to, directed)."""
    # Mermaid diagrams name each box once, as A[Label], then refer to it as A.
    text = re.sub(r"\\neq?(?![a-zA-Z])", "≠", text)  # LaTeX, not a line break followed by "eq"
    # A break inside a box's label, "File\nexists": there it is not LaTeX.
    text = MERMAID_NODE.sub(lambda m: m[0] if "$" in m[0] else
                            re.sub(r"(?<=[A-Za-z]{2})\\n(?=[a-z]{2})(?!eq|abla)", " ", m[0]), text)
    # Line breaks written inside a label; \nabla, \notin and the like are LaTeX.
    text = re.sub(r"\\n(?!(?:abla|ot|otin|u|i|eg|mid|leq|geq|exists|subseteq)(?![a-zA-Z]))|<br\s*/?>", " ", text)
    labels ={node: label for node, label in MERMAID_NODE.findall(text) if label.strip()}
    rest, found = [], set()
    for line in text.splitlines():
        candidate = MERMAID_NODE.sub(lambda m: m[2] or m[1], line)
        quoted = re.search(r"`([^`]+)`", candidate)  # `A -> B` (a note after it)
        candidate = quoted[1] if quoted else re.sub(r"\s*\([^)]*\)\s*$", "", candidate)
        match = None if line.lstrip().startswith("|") else ARROW.match(candidate)
        ends = match and [labels.get(match[1].strip(), match[1]), labels.get(match[3].strip(), match[3])]
        ends = ends and ["".join(tokens(e)) for e in ends]  # "HeadBaker" = "Head Baker"
        if not ends or not all(ends) or max(len(tokens(match[i])) for i in (1, 3)) > 6:
            rest.append(line)
            continue
        if match[2] in ("<--", "<-", "←"):
            ends.reverse()
        directed = match[2] not in ("--", "---", "—")
        found.add((*(ends if directed else sorted(ends)), directed))
    return "\n".join(rest), found


def agree(first, second, share=0.5):
    """Keep the lines of the first reader's output that the second reader also wrote.

    A line is kept when at least `share` of its three-word runs occur anywhere in the second
    output (short lines: all of their words), so line breaks and formatting may differ.
    Arrows are kept only if both readers drew the same arrow. Text made up by one reader is
    unlikely to be made up word for word by another, so it is dropped.
    """
    first, first_arrows = arrows(plain(first))
    second, second_arrows = arrows(plain(second))
    other = tokens(second)
    runs, words = set(zip(other, other[1:], other[2:])), set(other)
    kept = []
    for line in first.splitlines():
        mine = tokens(line)
        if len(mine) < 3:
            keep = all(w in words for w in mine)  # blank and separator lines are kept too
        else:
            mine_runs = list(zip(mine, mine[1:], mine[2:]))
            keep = sum(r in runs for r in mine_runs) >= share * len(mine_runs)
        if keep:
            kept.append(line)
    for start, end, directed in sorted(first_arrows & second_arrows):
        kept.append(f"{start} {'->' if directed else '--'} {end}")
    return "\n".join(kept)
