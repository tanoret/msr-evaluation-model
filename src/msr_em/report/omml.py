"""Compile a LaTeX subset to Office MathML (OMML), the equation format Word stores natively.

Why a compiler and not hand-written XML
---------------------------------------
The milestone report carries several hundred numbered equations. A single subscripted fraction is
roughly 40 lines of ``m:``-namespaced XML, so hand-writing them is not merely tedious, it is
untestable: an equation that renders as an empty box in Word looks identical in a diff to one that
renders correctly. Compiling from LaTeX means the *source* is reviewable by eye and the compiler is
covered by tests, so a malformed equation fails the build instead of shipping as a blank rectangle.

Why not an image
----------------
``ART_MSR_M3_FY25.docx`` stores its 125 equations as ``m:oMath`` elements, not pictures. Matching that
is not cosmetic: native equations stay searchable, reflow with the text, survive a font change, remain
editable by the reviewer in Word's equation editor, and are accessible to a screen reader. Rasterised
LaTeX loses all five properties.

Scope of the accepted subset
----------------------------
Structures: fractions, radicals with optional index, sub/superscripts in either order, n-ary
operators with limits, auto-sized delimiters, matrices and cases, accents, over/underbars, limits,
multi-line aligned arrays, and function application. Symbols: the Greek alphabet, the relational and
binary operators used in transport and kinetics, and the calculus symbols. Everything accepted is
listed in :data:`SYMBOLS` and :data:`_NARY` or handled by a named branch of :meth:`_Parser._command`.

An unrecognised command raises :class:`OmmlError` rather than being dropped. This is the important
design choice in the module. Silently emitting nothing for ``\\unknown`` would produce an equation that
is subtly wrong, with a factor missing. A build that stops and names the line at fault is far better in
a technical report than a factor that quietly disappears.

Italic convention
-----------------
OMML italicises single Latin letters in a math run by default. This is the ISO 80000-2 convention for
scalar variables, so ``x`` and ``T`` need no markup. Symbols that must stay upright are wrapped in
``m:nor`` via ``\\mathrm`` or ``\\text``. These are the unit symbols, the dimensionless groups
``Re``/``Nu``/``Pr``, chemical formulae, function names, and the differential ``d``. Multi-letter
identifiers are not auto-detected as upright. A heuristic cannot distinguish ``\\Delta T`` from
``\\mathrm{Nu}``, and the two must render differently.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from xml.sax.saxutils import escape

__all__ = [
    "SYMBOLS",
    "OmmlError",
    "latex_to_omml",
    "run_properties",
]


class OmmlError(ValueError):
    """Raised when the LaTeX source cannot be compiled.

    Always carries the offending fragment. A report build that fails here is working as intended:
    the alternative is a blank box in a submitted deliverable.
    """


# --------------------------------------------------------------------------- #
# Symbol table
# --------------------------------------------------------------------------- #

#: LaTeX command -> Unicode character. Word renders these directly in Cambria Math; there is no
#: glyph substitution step, so anything here must exist in that font.
SYMBOLS: dict[str, str] = {
    # -- lower-case Greek
    "alpha": "\u03b1",
    "beta": "\u03b2",
    "gamma": "\u03b3",
    "delta": "\u03b4",
    "epsilon": "\u03b5",
    "varepsilon": "\u03f5",
    "zeta": "\u03b6",
    "eta": "\u03b7",
    "theta": "\u03b8",
    "vartheta": "\u03d1",
    "iota": "\u03b9",
    "kappa": "\u03ba",
    "lambda": "\u03bb",
    "mu": "\u03bc",
    "nu": "\u03bd",
    "xi": "\u03be",
    "pi": "\u03c0",
    "rho": "\u03c1",
    "varrho": "\u03f1",
    "sigma": "\u03c3",
    "varsigma": "\u03c2",
    "tau": "\u03c4",
    "upsilon": "\u03c5",
    "phi": "\u03c6",
    "varphi": "\u03d5",
    "chi": "\u03c7",
    "psi": "\u03c8",
    "omega": "\u03c9",
    # -- upper-case Greek
    "Gamma": "\u0393",
    "Delta": "\u0394",
    "Theta": "\u0398",
    "Lambda": "\u039b",
    "Xi": "\u039e",
    "Pi": "\u03a0",
    "Sigma": "\u03a3",
    "Upsilon": "\u03a5",
    "Phi": "\u03a6",
    "Psi": "\u03a8",
    "Omega": "\u03a9",
    # -- binary operators
    "cdot": "\u22c5",
    "times": "\u00d7",
    "div": "\u00f7",
    "pm": "\u00b1",
    "mp": "\u2213",
    "ast": "\u2217",
    "star": "\u22c6",
    "circ": "\u2218",
    "bullet": "\u2219",
    "oplus": "\u2295",
    "otimes": "\u2297",
    "wedge": "\u2227",
    "vee": "\u2228",
    # -- relations
    "leq": "\u2264",
    "le": "\u2264",
    "geq": "\u2265",
    "ge": "\u2265",
    "neq": "\u2260",
    "ne": "\u2260",
    "approx": "\u2248",
    "simeq": "\u2243",
    "sim": "\u223c",
    "equiv": "\u2261",
    "propto": "\u221d",
    "ll": "\u226a",
    "gg": "\u226b",
    "subset": "\u2282",
    "subseteq": "\u2286",
    "supset": "\u2283",
    "in": "\u2208",
    "notin": "\u2209",
    "ni": "\u220b",
    "triangleq": "\u225c",
    # -- arrows
    "to": "\u2192",
    "rightarrow": "\u2192",
    "longrightarrow": "\u27f6",
    "leftarrow": "\u2190",
    "leftrightarrow": "\u2194",
    "Rightarrow": "\u21d2",
    "Leftarrow": "\u21d0",
    "Leftrightarrow": "\u21d4",
    "mapsto": "\u21a6",
    "rightleftharpoons": "\u21cc",
    "uparrow": "\u2191",
    "downarrow": "\u2193",
    # -- calculus and logic
    "partial": "\u2202",
    "nabla": "\u2207",
    "infty": "\u221e",
    "forall": "\u2200",
    "exists": "\u2203",
    "nexists": "\u2204",
    "emptyset": "\u2205",
    "varnothing": "\u2205",
    "cup": "\u222a",
    "cap": "\u2229",
    "setminus": "\u2216",
    "therefore": "\u2234",
    "because": "\u2235",
    "neg": "\u00ac",
    "land": "\u2227",
    "lor": "\u2228",
    # -- delimiters and punctuation used as symbols
    "langle": "\u27e8",
    "rangle": "\u27e9",
    "lfloor": "\u230a",
    "rfloor": "\u230b",
    "lceil": "\u2308",
    "rceil": "\u2309",
    "vert": "|",
    "Vert": "\u2016",
    "backslash": "\\",
    "ldots": "\u2026",
    "cdots": "\u22ef",
    "vdots": "\u22ee",
    "ddots": "\u22f1",
    "prime": "\u2032",
    "degree": "\u00b0",
    "angle": "\u2220",
    "perp": "\u22a5",
    "parallel": "\u2225",
    "hbar": "\u210f",
    "ell": "\u2113",
    "Re": "\u211c",
    "Im": "\u2111",
    "aleph": "\u2135",
    "wp": "\u2118",
    "checkmark": "\u2713",
    # -- escaped literals
    "%": "%",
    "&": "&",
    "#": "#",
    "$": "$",
    "_": "_",
    "{": "{",
    "}": "}",
}

#: N-ary operators: command -> (glyph, default limit location).
#: ``undOvr`` stacks the limits above and below, which is right for sums and products; ``subSup``
#: places them to the side, which is the convention for integrals.
_NARY: dict[str, tuple[str, str]] = {
    "sum": ("\u2211", "undOvr"),
    "prod": ("\u220f", "undOvr"),
    "coprod": ("\u2210", "undOvr"),
    "int": ("\u222b", "subSup"),
    "iint": ("\u222c", "subSup"),
    "iiint": ("\u222d", "subSup"),
    "oint": ("\u222e", "subSup"),
    "bigcup": ("\u22c3", "undOvr"),
    "bigcap": ("\u22c2", "undOvr"),
    "bigoplus": ("\u2a01", "undOvr"),
    "bigotimes": ("\u2a02", "undOvr"),
}

#: Accents, as Unicode combining marks placed over the base.
_ACCENTS: dict[str, str] = {
    "dot": "\u0307",
    "ddot": "\u0308",
    "dddot": "\u20db",
    "hat": "\u0302",
    "widehat": "\u0302",
    "check": "\u030c",
    "breve": "\u0306",
    "acute": "\u0301",
    "grave": "\u0300",
    "tilde": "\u0303",
    "widetilde": "\u0303",
    "bar": "\u0304",
    "vec": "\u20d7",
    "mathring": "\u030a",
}

#: Function names typeset upright with ``m:func`` so Word applies function spacing.
_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "coth",
        "exp",
        "ln",
        "log",
        "lg",
        "det",
        "dim",
        "deg",
        "gcd",
        "hom",
        "ker",
        "arg",
        "erf",
        "erfc",
        "sgn",
        "tr",
    }
)

#: Operators that take stacked limits rather than a parenthesised argument.
_LIMIT_OPERATORS: frozenset[str] = frozenset({"lim", "limsup", "liminf", "max", "min", "sup", "inf", "argmax", "argmin"})

#: Horizontal space commands, in OMML's only available spacing primitive (a literal space run).
_SPACING: dict[str, str] = {
    ",": "\u2009",
    ":": "\u2005",
    ";": "\u2004",
    "!": "",
    "quad": "\u2003",
    "qquad": "\u2003\u2003",
    " ": " ",
}

#: ``\begin{env}`` -> (opening delimiter, closing delimiter, is_cases).
_MATRIX_ENVIRONMENTS: dict[str, tuple[str, str]] = {
    "matrix": ("", ""),
    "pmatrix": ("(", ")"),
    "bmatrix": ("[", "]"),
    "Bmatrix": ("{", "}"),
    "vmatrix": ("|", "|"),
    "Vmatrix": ("\u2016", "\u2016"),
}

_OPEN_TO_CLOSE = {"(": ")", "[": "]", "\\{": "\\}", "\u27e8": "\u27e9", "|": "|", "\u2016": "\u2016", ".": ""}


# --------------------------------------------------------------------------- #
# Abstract syntax tree
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Node:
    """Base class. Rendering is a method so each construct owns its own XML."""

    def render(self, ctx: _Context) -> str:  # pragma: no cover - abstract
        raise NotImplementedError


@dataclass(slots=True)
class _Row(_Node):
    """An ordered sequence of nodes, i.e. a group or the whole expression."""

    children: list[_Node] = field(default_factory=list)

    def render(self, ctx: _Context) -> str:
        children = list(self.children)
        # An OMML n-ary object owns its operand. An empty m:e followed by sibling
        # factors produces a visible empty-argument square in office renderers.
        for index in range(len(children) - 1, -1, -1):
            child = children[index]
            if isinstance(child, _Nary) and isinstance(child.body, _Row) and not child.body.children:
                end = index + 1
                while end < len(children):
                    following = children[end]
                    if isinstance(following, _Text) and following.text in ("+", "-", "=", ",", ";", "<", ">", "≤", "≥", "≈"):
                        break
                    end += 1
                operand = children[index + 1:end]
                children[index] = replace(child, body=_Row(operand) if operand else _Text("\u00a0", upright=True))
                del children[index + 1:end]
        merged: list[_Node] = []
        for child in children:
            if (merged and isinstance(child, _Text) and isinstance(merged[-1], _Text)
                    and (child.upright, child.bold) == (merged[-1].upright, merged[-1].bold)):
                merged[-1] = replace(child, text=merged[-1].text + child.text)
            else:
                merged.append(child)
        return "".join(child.render(ctx) for child in merged)


@dataclass(slots=True)
class _Text(_Node):
    """A literal run. ``upright`` maps to ``m:nor`` and suppresses OMML's default italic."""

    text: str
    upright: bool = False
    bold: bool = False

    def render(self, ctx: _Context) -> str:
        if not self.text:
            return ""
        math_pr = ""
        if self.upright or self.bold:
            inner = ("<m:nor/>" if self.upright else "") + ('<m:sty m:val="b"/>' if self.bold else "")
            math_pr = f"<m:rPr>{inner}</m:rPr>"
        return f'<m:r>{math_pr}{ctx.run_pr()}<m:t xml:space="preserve">{escape(self.text)}</m:t></m:r>'


@dataclass(slots=True)
class _Frac(_Node):
    numerator: _Node
    denominator: _Node
    #: ``bar`` is a normal fraction; ``lin`` renders inline as ``a/b``; ``noBar`` is a binomial.
    kind: str = "bar"

    def render(self, ctx: _Context) -> str:
        type_tag = "" if self.kind == "bar" else f'<m:type m:val="{self.kind}"/>'
        return (
            f"<m:f><m:fPr>{type_tag}{ctx.ctrl_pr()}</m:fPr>"
            f"<m:num>{self.numerator.render(ctx)}</m:num>"
            f"<m:den>{self.denominator.render(ctx)}</m:den></m:f>"
        )


@dataclass(slots=True)
class _Script(_Node):
    """Sub-, super-, or both. One node so ``x_i^2`` cannot become two stacked wrappers."""

    base: _Node
    sub: _Node | None = None
    sup: _Node | None = None

    def render(self, ctx: _Context) -> str:
        # Word strips zero-width spaces on save. A nonbreaking space preserves
        # an intentionally blank script base across Word and LibreOffice.
        base = self.base.render(ctx) or _Text("\u00a0", upright=True).render(ctx)
        if self.sub is not None and self.sup is not None:
            return (
                f"<m:sSubSup><m:sSubSupPr>{ctx.ctrl_pr()}</m:sSubSupPr>"
                f"<m:e>{base}</m:e><m:sub>{self.sub.render(ctx)}</m:sub>"
                f"<m:sup>{self.sup.render(ctx)}</m:sup></m:sSubSup>"
            )
        if self.sub is not None:
            return f"<m:sSub><m:sSubPr>{ctx.ctrl_pr()}</m:sSubPr><m:e>{base}</m:e><m:sub>{self.sub.render(ctx)}</m:sub></m:sSub>"
        if self.sup is not None:
            return f"<m:sSup><m:sSupPr>{ctx.ctrl_pr()}</m:sSupPr><m:e>{base}</m:e><m:sup>{self.sup.render(ctx)}</m:sup></m:sSup>"
        return base


@dataclass(slots=True)
class _PreScript(_Node):
    """Left-hand scripts, for nuclide notation such as a mass number before the symbol."""

    base: _Node
    sub: _Node | None = None
    sup: _Node | None = None

    def render(self, ctx: _Context) -> str:
        empty = _Text("\u00a0", upright=True)
        sub = (self.sub or empty).render(ctx)
        sup = (self.sup or empty).render(ctx)
        return (
            f"<m:sPre><m:sPrePr>{ctx.ctrl_pr()}</m:sPrePr>"
            f"<m:sub>{sub}</m:sub><m:sup>{sup}</m:sup>"
            f"<m:e>{self.base.render(ctx)}</m:e></m:sPre>"
        )


@dataclass(slots=True)
class _Radical(_Node):
    radicand: _Node
    degree: _Node | None = None

    def render(self, ctx: _Context) -> str:
        if self.degree is None:
            return f'<m:rad><m:radPr><m:degHide m:val="1"/>{ctx.ctrl_pr()}</m:radPr><m:deg/><m:e>{self.radicand.render(ctx)}</m:e></m:rad>'
        return (
            f"<m:rad><m:radPr>{ctx.ctrl_pr()}</m:radPr>"
            f"<m:deg>{self.degree.render(ctx)}</m:deg><m:e>{self.radicand.render(ctx)}</m:e></m:rad>"
        )


@dataclass(slots=True)
class _Nary(_Node):
    glyph: str
    limit_location: str
    lower: _Node | None
    upper: _Node | None
    body: _Node

    def render(self, ctx: _Context) -> str:
        sub_hide = '<m:subHide m:val="1"/>' if self.lower is None else ""
        sup_hide = '<m:supHide m:val="1"/>' if self.upper is None else ""
        lower = (self.lower or _Row([])).render(ctx)
        upper = (self.upper or _Row([])).render(ctx)
        return (
            f'<m:nary><m:naryPr><m:chr m:val="{escape(self.glyph)}"/>'
            f'<m:limLoc m:val="{self.limit_location}"/>{sub_hide}{sup_hide}{ctx.ctrl_pr()}</m:naryPr>'
            f"<m:sub>{lower}</m:sub><m:sup>{upper}</m:sup><m:e>{self.body.render(ctx)}</m:e></m:nary>"
        )


@dataclass(slots=True)
class _Delimited(_Node):
    """Auto-sized delimiters. ``m:d`` grows with its content, which is why ``\\left`` exists."""

    opening: str
    closing: str
    parts: list[_Node]
    separator: str = "|"

    def render(self, ctx: _Context) -> str:
        properties = [f'<m:begChr m:val="{escape(self.opening)}"/>' if self.opening != "(" else ""]
        if len(self.parts) > 1:
            properties.append(f'<m:sepChr m:val="{escape(self.separator)}"/>')
        properties.append(f'<m:endChr m:val="{escape(self.closing)}"/>' if self.closing != ")" else "")
        elements = "".join(f"<m:e>{part.render(ctx)}</m:e>" for part in self.parts)
        return f"<m:d><m:dPr>{''.join(properties)}{ctx.ctrl_pr()}</m:dPr>{elements}</m:d>"


@dataclass(slots=True)
class _Matrix(_Node):
    rows: list[list[_Node]]
    alignment: str = "center"
    align_equations: bool = False

    def render(self, ctx: _Context) -> str:
        columns = max((len(row) for row in self.rows), default=1)
        if self.align_equations:
            column_specs = "".join(
                f'<m:mc><m:mcPr><m:count m:val="1"/><m:mcJc m:val="{"right" if index % 2 == 0 else "left"}"/></m:mcPr></m:mc>'
                for index in range(columns)
            )
            spec = f'<m:plcHide m:val="1"/><m:cGp m:val="0"/><m:mcs>{column_specs}</m:mcs>'
        else:
            spec = f'<m:mcs><m:mc><m:mcPr><m:count m:val="{columns}"/><m:mcJc m:val="{self.alignment}"/></m:mcPr></m:mc></m:mcs>'
        body = "".join("<m:mr>" + "".join(f"<m:e>{cell.render(ctx) or _Text(chr(0x00a0), upright=True).render(ctx)}</m:e>" for cell in row) + "</m:mr>" for row in self.rows)
        return f"<m:m><m:mPr>{spec}{ctx.ctrl_pr()}</m:mPr>{body}</m:m>"


@dataclass(slots=True)
class _EquationArray(_Node):
    """Multi-line aligned equations (``aligned``, ``align``, ``gather``)."""

    lines: list[_Node]

    def render(self, ctx: _Context) -> str:
        body = "".join(f"<m:e>{line.render(ctx)}</m:e>" for line in self.lines)
        return f"<m:eqArr><m:eqArrPr>{ctx.ctrl_pr()}</m:eqArrPr>{body}</m:eqArr>"


@dataclass(slots=True)
class _Accent(_Node):
    mark: str
    base: _Node

    def render(self, ctx: _Context) -> str:
        return f'<m:acc><m:accPr><m:chr m:val="{escape(self.mark)}"/>{ctx.ctrl_pr()}</m:accPr><m:e>{self.base.render(ctx)}</m:e></m:acc>'


@dataclass(slots=True)
class _Bar(_Node):
    base: _Node
    position: str = "top"

    def render(self, ctx: _Context) -> str:
        return f'<m:bar><m:barPr><m:pos m:val="{self.position}"/>{ctx.ctrl_pr()}</m:barPr><m:e>{self.base.render(ctx)}</m:e></m:bar>'


@dataclass(slots=True)
class _Function(_Node):
    name: str
    argument: _Node
    subscript: _Node | None = None
    superscript: _Node | None = None

    def render(self, ctx: _Context) -> str:
        return (
            f"<m:func><m:funcPr>{ctx.ctrl_pr()}</m:funcPr>"
            f"<m:fName>{_Script(_Text(self.name, upright=True), self.subscript, self.superscript).render(ctx)}</m:fName>"
            f"<m:e>{self.argument.render(ctx)}</m:e></m:func>"
        )


@dataclass(slots=True)
class _LowerLimit(_Node):
    """``\\lim_{x \\to 0}`` and friends: operator with its limit set underneath."""

    operator: _Node
    limit: _Node

    def render(self, ctx: _Context) -> str:
        return (
            f"<m:limLow><m:limLowPr>{ctx.ctrl_pr()}</m:limLowPr>"
            f"<m:e>{self.operator.render(ctx)}</m:e><m:lim>{self.limit.render(ctx)}</m:lim></m:limLow>"
        )


@dataclass(slots=True)
class _Group(_Node):
    """A brace group. Transparent when rendered; it only exists to bound parsing."""

    child: _Node

    def render(self, ctx: _Context) -> str:
        return self.child.render(ctx)


# --------------------------------------------------------------------------- #
# Render context
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Context:
    """Run properties threaded through rendering.

    Inline math uses 11 point Cambria Math. Display equations request 12 point.
    Latin and complex-script sizes agree, so mixed expressions keep one scale.
    """

    half_points: int = 22
    complex_half_points: int = 22

    def run_pr(self) -> str:
        return (
            '<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>'
            f'<w:sz w:val="{self.half_points}"/><w:szCs w:val="{self.complex_half_points}"/></w:rPr>'
        )

    def ctrl_pr(self) -> str:
        """Control properties. Word uses these for the glyph of the structure itself."""
        return (
            '<m:ctrlPr><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>'
            f'<w:sz w:val="{self.half_points}"/><w:szCs w:val="{self.complex_half_points}"/></w:rPr></m:ctrlPr>'
        )


def run_properties(half_points: int = 22, complex_half_points: int = 22) -> str:
    """The ``w:rPr`` used inside math runs, exposed so surrounding prose can match it."""
    return _Context(half_points, complex_half_points).run_pr()


# --------------------------------------------------------------------------- #
# Tokeniser
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # 'char' | 'command' | 'open' | 'close' | 'sub' | 'sup' | 'amp' | 'newline' | 'eof'
    value: str


def _tokenise(source: str) -> list[_Token]:
    tokens: list[_Token] = []
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        if char == "\\":
            if index + 1 >= length:
                raise OmmlError("trailing backslash with no command")
            nxt = source[index + 1]
            if nxt == "\\":
                tokens.append(_Token("newline", "\\\\"))
                index += 2
                continue
            if nxt.isalpha():
                end = index + 1
                while end < length and source[end].isalpha():
                    end += 1
                tokens.append(_Token("command", source[index + 1 : end]))
                index = end
                continue
            # Single non-alphabetic escape: \, \; \{ \% and so on.
            tokens.append(_Token("command", nxt))
            index += 2
            continue
        if char == "{":
            tokens.append(_Token("open", char))
        elif char == "}":
            tokens.append(_Token("close", char))
        elif char == "_":
            tokens.append(_Token("sub", char))
        elif char == "^":
            tokens.append(_Token("sup", char))
        elif char == "&":
            tokens.append(_Token("amp", char))
        elif char in " \t\n\r":
            index += 1
            continue
        else:
            tokens.append(_Token("char", char))
        index += 1
    tokens.append(_Token("eof", ""))
    return tokens


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #


class _Parser:
    """Recursive descent over the token stream.

    Scripts bind to the preceding atom, which is why :meth:`_parse_row` attaches them by mutating the
    last node rather than by precedence climbing: ``x_i^2`` and ``x^2_i`` must produce the same
    ``m:sSubSup``, and a separate pass for each script would nest two wrappers and render wrongly.
    """

    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens = _tokenise(source)
        self.position = 0

    # -- token helpers ----------------------------------------------------- #

    def _peek(self) -> _Token:
        return self.tokens[self.position]

    def _next(self) -> _Token:
        token = self.tokens[self.position]
        self.position += 1
        return token

    def _expect(self, kind: str) -> _Token:
        token = self._next()
        if token.kind != kind:
            raise OmmlError(f"expected {kind} but found {token.kind} {token.value!r} in {self.source!r}")
        return token

    # -- entry point ------------------------------------------------------- #

    def parse(self) -> _Node:
        row = self._parse_row(stop={"eof"})
        if self._peek().kind != "eof":
            raise OmmlError(f"unconsumed input at {self._peek().value!r} in {self.source!r}")
        return row

    def _parse_row(self, stop: set[str]) -> _Row:
        children: list[_Node] = []
        while True:
            token = self._peek()
            if token.kind in stop:
                break
            if token.kind == "eof":
                if "eof" in stop:
                    break
                raise OmmlError(f"unexpected end of input in {self.source!r}")
            if token.kind in ("sub", "sup"):
                self._attach_script(children)
                continue
            children.append(self._parse_atom())
        return _Row(children)

    def _attach_script(self, children: list[_Node]) -> None:
        """Bind a script to the atom on its left, merging with any script already there."""
        token = self._next()
        if not children:
            raise OmmlError(f"'{token.value}' has nothing to attach to in {self.source!r}")
        argument = self._parse_script_argument()
        base = children[-1]
        if isinstance(base, _Script):
            if token.kind == "sub":
                if base.sub is not None:
                    raise OmmlError(f"two subscripts on one base in {self.source!r}")
                base.sub = argument
            else:
                if base.sup is not None:
                    raise OmmlError(f"two superscripts on one base in {self.source!r}")
                base.sup = argument
            return
        if isinstance(base, _PreScript):
            if token.kind == "sub":
                base.sub = argument
            else:
                base.sup = argument
            return
        # An n-ary operator written as \sum_{i}^{n} attaches its limits, not scripts.
        if isinstance(base, _Nary):
            if token.kind == "sub":
                base.lower = argument
            else:
                base.upper = argument
            return
        if isinstance(base, _LowerLimit):
            base.limit = argument
            return
        children[-1] = _Script(base=base, **{"sub" if token.kind == "sub" else "sup": argument})

    def _parse_script_argument(self) -> _Node:
        """A script takes one group, one command, or exactly one character. ``x^12`` is ``x^1`` then 2."""
        token = self._peek()
        if token.kind == "open":
            return self._parse_group()
        if token.kind in ("char", "command"):
            return self._parse_atom()
        raise OmmlError(f"invalid script argument {token.value!r} in {self.source!r}")

    def _parse_group(self) -> _Node:
        self._expect("open")
        row = self._parse_row(stop={"close"})
        self._expect("close")
        return _Group(row)

    def _parse_atom(self) -> _Node:
        token = self._next()
        if token.kind == "char":
            return _Text(token.value)
        if token.kind == "open":
            self.position -= 1
            return self._parse_group()
        if token.kind == "command":
            return self._command(token.value)
        if token.kind == "amp":
            # Outside a matrix or array an ampersand is not an alignment point.
            return _Text("")
        if token.kind == "newline":
            return _Text("")
        raise OmmlError(f"unexpected token {token.kind} {token.value!r} in {self.source!r}")

    # -- commands ---------------------------------------------------------- #

    def _command(self, name: str) -> _Node:
        if name in ("frac", "dfrac", "tfrac"):
            return _Frac(self._required_argument(), self._required_argument())
        if name == "binom":
            return _Frac(self._required_argument(), self._required_argument(), kind="noBar")
        if name == "sfrac":
            return _Frac(self._required_argument(), self._required_argument(), kind="lin")
        if name == "sqrt":
            degree = self._optional_bracket_argument()
            return _Radical(self._required_argument(), degree)
        if name in _NARY:
            glyph, location = _NARY[name]
            return _Nary(glyph, location, None, None, _Row([]))
        if name in _ACCENTS:
            return _Accent(_ACCENTS[name], self._required_argument())
        if name in ("overline", "overbar"):
            return _Bar(self._required_argument(), "top")
        if name in ("underline", "underbar"):
            return _Bar(self._required_argument(), "bot")
        if name in _FUNCTIONS:
            subscript = superscript = None
            while self._peek().kind in ("sub", "sup"):
                kind = self._next().kind
                value = self._parse_script_argument()
                if kind == "sub":
                    subscript = value
                else:
                    superscript = value
            return _Function(name, self._function_argument(), subscript, superscript)
        if name in _LIMIT_OPERATORS:
            if self._peek().kind == "sub":
                return _LowerLimit(_Text(name, upright=True), _Row([]))
            if self._peek().kind in ("close", "eof", "amp", "newline"):
                return _Text(name, upright=True)
            return _Function(name, self._function_argument())
        if name in ("mathrm", "mathsf", "mathtt", "text", "textrm", "operatorname", "mbox"):
            return _Text(self._literal_argument(), upright=True)
        if name in ("mathbf", "textbf", "bm", "boldsymbol"):
            return _Text(self._literal_argument(), upright=name in ("textbf",), bold=True)
        if name in ("mathit", "textit"):
            return _Text(self._literal_argument())
        if name in _SPACING:
            return _Text(_SPACING[name])
        if name == "left":
            return self._delimited()
        if name == "right":
            raise OmmlError(f"\\right with no matching \\left in {self.source!r}")
        if name == "begin":
            return self._environment()
        if name == "end":
            raise OmmlError(f"\\end with no matching \\begin in {self.source!r}")
        if name == "prescript":
            # \prescript{sub}{sup}{base}, used for nuclide notation.
            sub = self._required_argument()
            sup = self._required_argument()
            return _PreScript(self._required_argument(), sub, sup)
        if name in SYMBOLS:
            # No ``m:nor``: the template carries none on any of its 559 math runs, so Greek variables
            # inherit Word's default math italic (ISO 80000-2) and operator glyphs are unaffected
            # either way. ``m:nor`` is reserved for ``\mathrm``/``\text``, where it is load-bearing.
            return _Text(SYMBOLS[name])
        raise OmmlError(
            f"unknown command '\\{name}' in {self.source!r}. Add it to SYMBOLS or extend _Parser._command; "
            "it is deliberately not ignored, because dropping it would silently alter the equation."
        )

    def _required_argument(self) -> _Node:
        token = self._peek()
        if token.kind == "open":
            return self._parse_group()
        if token.kind in ("char", "command"):
            return self._parse_atom()
        raise OmmlError(f"missing required argument in {self.source!r}")

    def _optional_bracket_argument(self) -> _Node | None:
        """``\\sqrt[3]{x}``. Brackets are ordinary characters, so this scans for them by hand."""
        if self._peek().kind != "char" or self._peek().value != "[":
            return None
        self._next()
        children: list[_Node] = []
        while not (self._peek().kind == "char" and self._peek().value == "]"):
            if self._peek().kind == "eof":
                raise OmmlError(f"unterminated '[' in {self.source!r}")
            if self._peek().kind in ("sub", "sup"):
                self._attach_script(children)
                continue
            children.append(self._parse_atom())
        self._next()
        return _Row(children)

    def _literal_argument(self) -> str:
        """Characters of a ``\\text``-like argument, with recognised symbols substituted."""
        self._expect("open")
        pieces: list[str] = []
        depth = 1
        while True:
            token = self._next()
            if token.kind == "open":
                depth += 1
                continue
            if token.kind == "close":
                depth -= 1
                if depth == 0:
                    break
                continue
            if token.kind == "eof":
                raise OmmlError(f"unterminated text argument in {self.source!r}")
            if token.kind == "command":
                if token.value in SYMBOLS:
                    pieces.append(SYMBOLS[token.value])
                elif token.value in _SPACING:
                    pieces.append(_SPACING[token.value])
                else:
                    raise OmmlError(f"'\\{token.value}' is not allowed inside a text argument in {self.source!r}")
                continue
            pieces.append(token.value)
        return "".join(pieces)

    def _function_argument(self) -> _Node:
        """``\\sin x`` takes the next atom; ``\\sin(x)`` takes the parenthesised group."""
        while self._peek().kind == "command" and self._peek().value in _SPACING:
            self._next()
        token = self._peek()
        if token.kind == "eof":
            return _Text("\u00a0", upright=True)
        if token.kind == "char" and token.value == "(":
            children: list[_Node] = []
            self._next()
            depth = 1
            while True:
                nxt = self._peek()
                if nxt.kind == "eof":
                    raise OmmlError(f"unterminated '(' after function in {self.source!r}")
                if nxt.kind == "char" and nxt.value == "(":
                    depth += 1
                if nxt.kind == "char" and nxt.value == ")":
                    depth -= 1
                    if depth == 0:
                        self._next()
                        break
                if nxt.kind in ("sub", "sup"):
                    self._attach_script(children)
                    continue
                children.append(self._parse_atom())
            return _Delimited("(", ")", [_Row(children)])
        if token.kind in ("char", "command", "open"):
            nodes = [self._parse_atom()]
            while self._peek().kind in ("sub", "sup"):
                self._attach_script(nodes)
            return nodes[0]
        return _Text("\u00a0", upright=True)

    def _delimited(self) -> _Node:
        opening = self._delimiter_token()
        row = self._parse_row_until_right()
        closing = self._delimiter_token()
        return _Delimited(opening, closing, [row])

    def _delimiter_token(self) -> str:
        token = self._next()
        if token.kind == "char":
            if token.value in "()[]|":
                return token.value
            if token.value == ".":
                return ""
            raise OmmlError(f"{token.value!r} is not a delimiter in {self.source!r}")
        if token.kind == "command":
            if token.value in ("{", "}"):
                return token.value
            if token.value in SYMBOLS:
                return SYMBOLS[token.value]
            raise OmmlError(f"'\\{token.value}' is not a delimiter in {self.source!r}")
        raise OmmlError(f"expected a delimiter in {self.source!r}")

    def _parse_row_until_right(self) -> _Row:
        children: list[_Node] = []
        while True:
            token = self._peek()
            if token.kind == "command" and token.value == "right":
                self._next()
                break
            if token.kind == "eof":
                raise OmmlError(f"\\left with no matching \\right in {self.source!r}")
            if token.kind in ("sub", "sup"):
                self._attach_script(children)
                continue
            children.append(self._parse_atom())
        return _Row(children)

    def _environment(self) -> _Node:
        name = self._literal_argument()
        rows = self._environment_rows(name)
        if name in _MATRIX_ENVIRONMENTS:
            opening, closing = _MATRIX_ENVIRONMENTS[name]
            matrix = _Matrix(rows)
            if opening:
                return _Delimited(opening, closing, [matrix])
            return matrix
        if name == "cases":
            return _Delimited("{", "", [_Matrix(rows, alignment="left")])
        if name in ("aligned", "align", "align*", "split"):
            # Explicit right/left columns preserve alignment in both Word and
            # LibreOffice. Literal ampersands in eqArr render as text in the latter.
            return _Matrix(rows, align_equations=True)
        if name in ("gather", "gathered"):
            return _EquationArray([_Row(cells) for cells in rows])
        if name == "array":
            # Column specification is accepted and ignored; OMML has no per-column alignment here.
            return _Matrix(rows)
        raise OmmlError(f"unknown environment {name!r} in {self.source!r}")

    def _environment_rows(self, name: str) -> list[list[_Node]]:
        if name == "array" and self._peek().kind == "open":
            self._literal_argument()  # discard the column spec
        rows: list[list[_Node]] = []
        current: list[_Node] = []
        cell: list[_Node] = []

        def close_cell() -> None:
            current.append(_Row(list(cell)))
            cell.clear()

        while True:
            token = self._peek()
            if token.kind == "command" and token.value == "end":
                self._next()
                closing = self._literal_argument()
                if closing != name:
                    raise OmmlError(f"\\begin{{{name}}} closed by \\end{{{closing}}} in {self.source!r}")
                break
            if token.kind == "eof":
                raise OmmlError(f"unterminated environment {name!r} in {self.source!r}")
            if token.kind == "amp":
                self._next()
                close_cell()
                continue
            if token.kind == "newline":
                self._next()
                # LaTeX row spacing is layout metadata, not mathematical text.
                if self._peek().kind == "char" and self._peek().value == "[":
                    self._optional_bracket_argument()
                close_cell()
                rows.append(list(current))
                current.clear()
                continue
            if token.kind in ("sub", "sup"):
                self._attach_script(cell)
                continue
            cell.append(self._parse_atom())
        close_cell()
        if any(isinstance(node, _Row) and node.children for node in current) or not rows:
            rows.append(list(current))
        return rows


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


def latex_to_omml(latex: str, *, half_points: int = 22, display: bool = False) -> str:
    """Compile ``latex`` to an ``m:oMath`` element.

    :param latex: source in the accepted subset.
    :param half_points: font size in half-points, matching ``w:sz`` and ``w:szCs``.
    :param display: wrap in ``m:oMathPara`` for full-size display math. Inline math defaults off.
    :raises OmmlError: if the source cannot be compiled. Never returns partial output.
    """
    if not latex or not latex.strip():
        raise OmmlError("empty equation source")
    context = _Context(half_points=half_points, complex_half_points=half_points)
    body = _Parser(latex).parse().render(context)
    if not body:
        raise OmmlError(f"{latex!r} compiled to no content")
    math = f"<m:oMath>{body}</m:oMath>"
    if display:
        return '<m:oMathPara><m:oMathParaPr><m:jc m:val="center"/></m:oMathParaPr>' + math + "</m:oMathPara>"
    return math
