"""Whether a formula in an answer is written as the cited page writes it. A changed sign, power
or letter is too small for the word checks to see."""
import re
import unicodedata

import mathtext

# Names that stand inside a formula. Any other run of three letters is a word of the sentence.
FUNCTIONS = mathtext.FUNCTIONS | {"sum", "var", "cov", "binom", "bar"}
SHORT_WORDS = set("is in of or if to at we be so as an it on by no".split())
SAME = str.maketrans({"−": "-", "–": "-", "’": "'", "′": "'", "·": "*", "⋅": "*", "∗": "*",
                      "×": "*"})
# Signs typed with two characters, and a speed written out.
TYPED = ((">=", "≥"), ("<=", "≤"), ("!=", "≠"), ("=\u0338", "≠"), ("->", "→"))
PER_HOUR = re.compile(r"\b(k?m)\s+per\s+hour\b")
ACCENTS = re.compile("[\u0302-\u0307]")  # x̄ is also written "¯X": the bar is not compared
LIMITS = re.compile("([∑∏])_(?:\\{[^{}]*\\}|\\w)(?:\x05(?:\\{[^{}]*\\}|\\w))?")
# A symbol, a root of one, or a function of one: "r!", "√n", "P(B)".
ONE_THING = re.compile(r"\s*(?:√\s*)?(?:[\w!']+(?:\s*\([^()]*\))?|\([^()]*\)!?)\s*")
# A space, or a line break where the formula plainly goes on.
GAP = r"(?:[ \t]*|(?<=[=+\-/*(√∑])[ \t]*\n\s*|[ \t]*\n\s*(?=[=+\-/*)]))"
STRONG = set("=+^<>≤≥±√∑")
# What would carry a formula on: "1/p" is not what "1/p2" says.
BEFORE, AFTER = set("+-/*^"), set("+-/*^!'")
DASH_BEFORE = re.compile(r"(?:(?<=[A-Za-z]{3})|^)[ \t]*-$", re.M)
DASH_AFTER = re.compile(r"^- *(?=[A-Za-z]{3})")
# The converter's mark for a power or subscript beside a bracket that it could not place.
UNPLACED = re.compile(r"[\^_]\s*\{?\s*\?")


def _normal(text):
    """text with one spelling for what can be written several ways."""
    text = re.sub(r"</?su[bp]>", "", mathtext.readable(text))
    text = re.sub(r"\(([^()]+?) choose ([^()]+?)\)", r"binom(\1, \2)", text)
    strong = text.replace("^", "\x05")  # kept until the runs are found
    text = ACCENTS.sub("", unicodedata.normalize("NFKD", strong)).replace("¯", "")
    for typed, sign in TYPED:  # after NFKD, which would split ≠ into "=" and a stroke
        text = text.replace(typed, sign)
    text = PER_HOUR.sub(r"\1/h", text)
    return text.translate(SAME)


def _unbracketed(text):
    """text without the brackets round one product, which say nothing: "((n−r)!)" is
    "(n−r)!"."""
    open_, needless = [], set()  # per open bracket: where it is, and whether it holds a sum
    for at, char in enumerate(text):
        if char == "(":
            open_.append([at, False])
        elif char == ")" and open_:
            start, holds = open_.pop()
            # Under a "/", brackets round more than one thing say what is divided by.
            under = text[:start].rstrip().endswith("/") and not ONE_THING.fullmatch(text[start + 1:at])
            if not holds and not under:
                needless |= {start, at}
        elif char in "+-/=<>≤≥±" and open_:
            open_[-1][1] = True
    return "".join(c for at, c in enumerate(text) if at not in needless)


def _plain(text):
    """_normal(text) without the marks of powers, indexes and needless brackets, and without
    the limits of a sum or product, which answers leave out."""
    text = LIMITS.sub(r"\1", text)
    text = re.sub("\x05\\(([^()]*)\\)", r"\1", text)  # x^(n-k)
    text = re.sub("[\x05_{}$]", "", text)
    return _unbracketed(text)


def _is_word(chunk):
    return (chunk.casefold().strip(".,;:") in SHORT_WORDS
            or any(w.casefold() not in FUNCTIONS for w in re.findall(r"[A-Za-z]{3,}", chunk)))


def _runs(claim):
    """The stretches of an answer that are formulas: symbols between words, with an operator."""
    run, found = [], []
    claim = re.sub(r"\b(?:equals|is equal to)\b", "=", claim)
    for chunk in [*_normal(claim).split(), "end"]:
        if not _is_word(chunk):
            run.append(chunk)
            said = " ".join(run)
            # A comma inside brackets, as in "binom(n, x)", does not end the formula.
            if chunk[-1] not in ".,;:?" or said.count("(") > said.count(")"):
                continue
        text = " ".join(run).strip(" .,;:?=\"*")  # "W = the mean": no formula
        run = []
        marks = set(text.replace("\x05", "^"))
        if (any(c.isalpha() for c in text)
                # A minus alone is more often a dash, unless it stands inside brackets.
                and (marks & STRONG or re.search(r"\([^()]*-[^()]*\)", text)
                     # "I/O" and "A/B" are names, not quotients.
                     or "/" in marks and not re.fullmatch(r"[A-Z/&]+", text))):
            found.append(text)
    return found


def _written(run, page):
    """Whether the page holds the formula, and it is not only a part of a longer one there."""
    wanted = "".join(_plain(run).split())
    for found in re.finditer(GAP.join(map(re.escape, wanted)), page):
        before, after = page[:found.start()], page[found.end():]
        if before[-1:].isalnum() and wanted[:1].isalnum():
            continue
        # A dash beside a word, as in "Little's law - L = λW", is not a minus.
        before, rest = DASH_BEFORE.sub("", before.rstrip(" ")), DASH_AFTER.sub("", after.lstrip(" "))
        if before[-1:] in BEFORE or after[:1].isalnum() or after[:1] in ("(", "[") or rest[:1] in AFTER:
            continue
        return True
    return False


def _bones(text):
    """The letters, numbers and operators of a formula, without its brackets and spaces."""
    return re.sub(r"[\s()\[\]?]", "", _plain(text))


def unplaced(claim, page):
    """The first formula of the answer that rests on a line of the page with a power or
    subscript the converter could not place, or None. Where it belongs, and so what the
    formula is, is not known."""
    marked = [_bones(_normal(line)) for line in page.split("\n") if UNPLACED.search(line)]
    if not marked:
        return None
    if UNPLACED.search(claim):
        return claim
    return next((run for run in _runs(claim)
                 if any(_bones(run) in line for line in marked)), None)


def miscopied(claim, question, page):
    """The first formula of the answer that the page does not hold as written, or None.
    A bare comparison such as "P(X > 15)" may come from the question instead."""
    held, asked = _plain(_normal(page)), _plain(_normal(question))
    for run in _runs(claim):
        if not (_written(run, held) or "=" not in run and _written(run, asked)):
            return _plain(run)
    return None
