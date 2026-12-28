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


def _bracketed(text):
    """text, in brackets unless it is one thing."""
    text = text.strip()
    if re.fullmatch(r"[^\W_]+|.|\d+(?:\.\d+)?", text) or (
            text[:1] == "(" and text[-1:] == ")" and text.count("(") == 1):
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
        return token + (inner if re.fullmatch(r"[^\W_]+|.", inner) else f"({inner})"), at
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
        return name + " ", at
    if name == "frac":
        top, at = _group(tokens, at)
        bottom, at = _group(tokens, at)
        return f"{_bracketed(top)}/{_bracketed(bottom)}", at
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


def plain(latex):
    """One equation's LaTeX as plain text, or None if any of it is not understood."""
    try:
        text, _ = _run(TOKEN.findall(latex), 0, None)
    except (_Unread, RecursionError):
        return None
    text = " ".join(text.split())
    text = re.sub(r"(?<=[^\s(\[=+-]) ([+-])(?=\w)", r" \1 ", text)
    return re.sub(r"([(\[]) | ([)\],;])", r"\1\2", text)


def readable(text):
    """text with each equation in it written as plain text."""
    def one(found):
        said = plain(found[2]) if MARKUP.search(found[2]) else None
        return found[0] if said is None else said

    return MATH.sub(one, text)
