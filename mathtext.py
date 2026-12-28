"""Equations the converter writes as LaTeX, as one line of plain text: what a student reads in an
answer and what the search and the checks compare. Anything not understood stays as written."""
import re

# $...$ or $$...$$ holding a command, a power or an index. A price such as "$5 to $10" holds none.
MATH = re.compile(r"(?<![\\$])(\${1,2})(?![\s$])((?:\\.|[^$\\\n])+?)(?<![\s\\])\1(?!\$)")
MARKUP = re.compile(r"\\[A-Za-z]|[_^]\{")
SYMBOLS = dict(zip(
    "alpha beta gamma delta varepsilon epsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi "
    "varpi rho varrho sigma varsigma tau upsilon varphi phi chi psi omega Gamma Delta Theta Lambda "
    "Xi Pi Sigma Upsilon Phi Psi Omega times div pm mp le ge ne approx equiv infty to leftarrow "
    "Rightarrow Leftarrow Leftrightarrow leftrightarrow in notin subset subseteq supset supseteq cup "
    "cap emptyset forall exists neg wedge vee partial nabla cdot ldots cdots propto sim ll gg angle "
    "perp parallel circ oplus otimes hbar ell sum prod coprod int iint iiint oint bigcup bigcap "
    "bigvee bigwedge vert Vert langle rangle lfloor rfloor lceil rceil".split(),
    "αβγδεϵζηθϑικλμνξπϖρϱσςτυφϕχψωΓΔΘΛΞΠΣΥΦΨΩ×÷±∓≤≥≠≈≡∞→←⇒⇐⇔↔∈∉⊂⊆⊃⊇∪∩∅∀∃¬∧∨∂∇·…⋯∝∼≪≫∠⊥∥∘⊕⊗ℏℓ"
    "∑∏∐∫∬∭∮⋃⋂⋁⋀|‖⟨⟩⌊⌋⌈⌉"))
# Written with a space on both sides.
SPACED = set("×÷±∓≤≥≠≈≡→←⇒⇐⇔↔∈∉⊂⊆⊃⊇∪∩∧∨∝∼≪≫⊕⊗")
FUNCTIONS = set("sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth log ln lg exp lim "
                "max min sup inf det dim ker gcd deg arg Pr".split())
# Kept as words, as no single character says the same on every computer.
NAMED = set("overline underline hat tilde dot ddot bar vec check acute grave breve boxed "
            "underbrace overbrace".split())
TOKEN = re.compile(r"\\\\|\\[A-Za-z]+|\\.|\S|\s+")


# Marks left while reading, so that _settled can see what ends up beside what: the end of a power
# or index, the two ends of a fraction, and the start of a function's name.
END, TOP, BOTTOM, NAME = "\x01", "\x02", "\x03", "\x04"
# One character, or a number.
ONE = r"\d+(?:\.\d+)?|."


class _Unread(Exception):
    pass


def _group(tokens, at):
    """The text of the {group} or single token at tokens[at], and where it ends."""
    while at < len(tokens) and tokens[at].isspace():
        at += 1
    if at >= len(tokens):
        raise _Unread
    if tokens[at] == "{":
        return _run(tokens, at + 1, "}")
    return _one(tokens, at)


def _bare(text):
    """text without the marks."""
    return re.sub(f"[{END}{TOP}{BOTTOM}{NAME}]", "", text)


def _enclosed(text):
    """Whether one pair of brackets holds all of text: "(a+b)", but not "(a)(b)"."""
    if text[:1] != "(":
        return False
    depth = 0
    for at, char in enumerate(text):
        depth += {"(": 1, ")": -1}.get(char, 0)
        if not depth:
            return at == len(text) - 1
    return False


def _bracketed(text):
    """text, in brackets unless it is one thing."""
    text = text.strip()
    said = _bare(text)
    if re.fullmatch(rf"[^\W_]+|{ONE}", said) or _enclosed(said):
        return text
    return f"({text})"


def _one(tokens, at):
    token = tokens[at]
    at += 1
    if token.isspace():
        return " ", at
    if token in ("_", "^"):
        inner, at = _group(tokens, at)
        inner = inner.strip()
        if token == "^" and inner == "∘":
            return "°", at
        # x^(2n), not x^2n, which is x^2 times n. A named index such as x_max stays as it is.
        alone = ONE + (r"|[^\W\d_]+" if token == "_" else "")
        said = _bare(inner)
        return token + (inner if re.fullmatch(alone, said) else f"({inner})") + END, at
    if token == "{":
        return _run(tokens, at, "}")
    if token in ("}", "&", "$"):
        raise _Unread
    if not token.startswith("\\"):
        return (f" {token} " if token in "=<>" or token in SPACED else token), at
    name = token[1:]
    if name in SYMBOLS:
        char = SYMBOLS[name]
        return (f" {char} " if char in SPACED else char), at
    if name in FUNCTIONS:
        return NAME + name + " ", at
    if name == "frac":
        top, at = _group(tokens, at)
        bottom, at = _group(tokens, at)
        bottom = bottom.strip()
        if not re.fullmatch(ONE, _bare(bottom)):
            # 1/(2n), not 1/2n
            bottom = bottom if _enclosed(_bare(bottom)) else f"({bottom})"
        return f"{TOP}{_bracketed(top)}/{bottom}{BOTTOM}", at
    if name == "sqrt":
        degree = ""
        while at < len(tokens) and tokens[at].isspace():
            at += 1
        if at < len(tokens) and tokens[at] == "[":
            degree, at = _run(tokens, at + 1, "]")
        inner, at = _group(tokens, at)
        return (f"root({degree.strip()}, {inner.strip()})" if degree else f"√({inner.strip()})"), at
    if name in NAMED:
        inner, at = _group(tokens, at)
        return f"{name}({inner.strip()})", at
    if name == "mathbb":
        inner, at = _group(tokens, at)
        return {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ"}.get(inner.strip(), inner), at
    if name in ("left", "right"):
        while at < len(tokens) and tokens[at].isspace():
            at += 1
        if at < len(tokens) and tokens[at] == ".":
            return "", at + 1
        return "", at
    if name == "begin":
        kind, at = _group(tokens, at)
        if kind not in ("matrix", "aligned"):
            raise _Unread
        rows, cells, cell = [], [], ""
        while at < len(tokens) and tokens[at] != "\\end":
            if tokens[at] == "&":
                cells.append(cell.strip())
                cell, at = "", at + 1
            elif tokens[at] == "\\\\":
                rows.append(cells + [cell.strip()])
                cells, cell, at = [], "", at + 1
            else:
                part, at = _one(tokens, at)
                cell += part
        _, at = _group(tokens, at + 1)
        rows.append(cells + [cell.strip()])
        between = ", " if kind == "matrix" else " "
        return "[" + "; ".join(between.join(row) for row in rows) + "]", at
    if len(name) == 1 and not name.isalpha():
        if name == "|":
            return "‖", at
        return (" " if name in ",;: !" else name), at
    raise _Unread


def _run(tokens, at, end):
    text = ""
    while at < len(tokens):
        if tokens[at] == end:
            return text, at + 1
        part, at = _one(tokens, at)
        text += part
    if end:
        raise _Unread
    return text, at


def _settled(text):
    """text with its marks taken out, and a space or brackets put in wherever two formulas would
    otherwise read the same: x^2 n beside x^(2n), a(b/c) beside ab/c."""
    # Brackets round a fraction that has something against it, the innermost first.
    while found := re.search(f"{TOP}([^{TOP}{BOTTOM}]*){BOTTOM}", text):
        before = text[:found.start()].rstrip(" " + TOP)
        after = text[found.end():].lstrip(" " + TOP + BOTTOM + NAME)
        beside = (before[-1:] in (")", "]", "/", "°", END, BOTTOM) or before[-1:].isalnum()
                  or after[:1] in ("(", "[", "^", "_", "/", "!", "'", "∑", "∏", "∫") or after[:1].isalnum())
        # A function's name before it is not against it: "ln (a/b)".
        said = f"({found[1]})" if beside else found[1]
        text = text[:found.start()] + said + text[found.end():]
    text = re.sub(rf"(?<=[^\W_]){NAME}", " ", text).replace(NAME, "")
    text = re.sub(rf"{END}+(?=[^\W_])", " ", text)
    return text.replace(END, "")


def plain(latex):
    """One equation's LaTeX as plain text, or None if any of it is not understood."""
    try:
        text, _ = _run(TOKEN.findall(latex), 0, None)
    except (_Unread, RecursionError):
        return None
    text = " ".join(_settled(text).split())
    text = re.sub(r"(?<=[^\s(\[=+-]) ([+-])(?=\w)", r" \1 ", text)
    return re.sub(r"([(\[]) | ([)\],;])", r"\1\2", text)


def readable(text):
    """text with each equation in it written as plain text."""
    def one(found):
        said = plain(found[2]) if MARKUP.search(found[2]) else None
        return found[0] if said is None else said

    return MATH.sub(one, text)
