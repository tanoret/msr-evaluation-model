"""Tests for the LaTeX-to-OMML compiler.

An equation compiler is unusual among the modules here in that its failure mode is invisible at
runtime: Word renders a malformed ``m:oMath`` as an empty rectangle, or silently drops it, and the
build reports success either way. Nothing downstream can detect that. These tests are therefore the
only thing standing between a typo in the compiler and several hundred blank boxes in a submitted
deliverable, so they check the emitted element names directly rather than merely asserting that
compilation returned a string.

Two properties get the most attention:

* **Well-formedness under the real namespaces.** Every output is parsed with the ``m:`` and ``w:``
  prefixes bound to the OOXML math and wordprocessing namespaces. Word will not open a document whose
  ``document.xml`` is not well-formed, and a stray unescaped ``&`` from a symbol table entry is exactly
  the kind of defect that only shows up when the reviewer double-clicks the file.
* **Refusal to guess.** An unknown command must raise. The silent alternative is to drop the token,
  which turns ``\\rho \\unknowncmd c_p`` into ``ρc_p``. That is a different equation, and it looks
  entirely plausible on the page. A report reviewer cannot catch it. A failing build can.
"""

from __future__ import annotations

from xml.etree import ElementTree

import pytest

from msr_em.report.omml import SYMBOLS, OmmlError, latex_to_omml, run_properties

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

#: Bound so the fragments the compiler emits can be parsed without a surrounding document.
_WRAPPER = f'<root xmlns:m="{M}" xmlns:w="{W}">{{body}}</root>'


def parse(fragment: str) -> ElementTree.Element:
    """Parse a compiler fragment, failing the test if Word would reject it."""
    return ElementTree.fromstring(_WRAPPER.format(body=fragment))


def tag(local: str) -> str:
    return f"{{{M}}}{local}"


def math_text(fragment: str) -> str:
    """Concatenate every ``m:t`` in document order: the text a reader would see."""
    root = parse(fragment)
    return "".join(node.text or "" for node in root.iter(tag("t")))


def count(fragment: str, local: str) -> int:
    return len(parse(fragment).findall(f".//{tag(local)}"))


# --------------------------------------------------------------------------- #
# Well-formedness and the run properties that match the template
# --------------------------------------------------------------------------- #


class TestStructuralValidity:
    def test_output_is_a_single_omath_element(self) -> None:
        root = parse(latex_to_omml("x"))
        children = list(root)
        assert len(children) == 1
        assert children[0].tag == tag("oMath")

    def test_display_mode_wraps_the_math_in_a_centred_paragraph(self) -> None:
        """``m:oMathPara`` is how Word centres a display equation when no paragraph style does it."""
        root = parse(latex_to_omml("x", display=True))
        assert next(iter(root)).tag == tag("oMathPara")
        justification = root.find(f".//{tag('jc')}")
        assert justification is not None
        assert justification.get(f"{{{M}}}val") == "center"

    def test_inline_math_uses_cambria_math_at_body_size(self) -> None:
        """Inline math uses 11 point type with consistent complex-script sizing."""
        root = parse(latex_to_omml("x"))
        fonts = root.find(f".//{{{W}}}rFonts")
        size = root.find(f".//{{{W}}}sz")
        complex_size = root.find(f".//{{{W}}}szCs")
        assert fonts is not None and size is not None and complex_size is not None
        assert fonts.get(f"{{{W}}}ascii") == "Cambria Math"
        assert fonts.get(f"{{{W}}}hAnsi") == "Cambria Math"
        assert size.get(f"{{{W}}}val") == "22"
        assert complex_size.get(f"{{{W}}}val") == "22"

    def test_font_size_is_configurable_and_complex_size_tracks_it(self) -> None:
        root = parse(latex_to_omml("x", half_points=24))
        assert root.find(f".//{{{W}}}sz").get(f"{{{W}}}val") == "24"  # type: ignore[union-attr]
        assert root.find(f".//{{{W}}}szCs").get(f"{{{W}}}val") == "24"  # type: ignore[union-attr]

    def test_aligned_rows_preserve_alignment_markers(self) -> None:
        fragment = latex_to_omml(r"\begin{aligned} x &= 1 \\ y &= 2 \end{aligned}")
        assert math_text(fragment) == "x=1y=2"
        alignments = parse(fragment).findall(f".//{tag('mcJc')}")
        assert [x.get(f"{{{M}}}val") for x in alignments] == ["right", "left"]

    def test_intentionally_blank_math_arguments_survive_word_whitespace_cleanup(self) -> None:
        for source in (r"{}^{235}U", r"\begin{aligned} x &= a \\ &= b \end{aligned}"):
            fragment = latex_to_omml(source)
            assert "\u200b" not in fragment
            root = parse(fragment)
            for operand in root.findall(f".//{tag('e')}"):
                assert any(run.text for run in operand.iter(tag("t")))
            assert "\u00a0" in fragment

    def test_nary_operand_is_inside_the_operator_and_never_empty(self) -> None:
        root = parse(latex_to_omml(r"\sum_{i=1}^{N} \lambda_i C_i + q"))
        operand = root.find(f".//{tag('nary')}/{tag('e')}")
        assert ''.join(n.text or '' for n in operand.iter(tag('t'))) == "λiCi"

    def test_power_on_trigonometric_function_does_not_leave_an_empty_argument(self) -> None:
        root = parse(latex_to_omml(r"\cos^2(\pi z / H)"))
        assert root.find(f".//{tag('fName')}/{tag('sSup')}") is not None
        operand = root.find(f".//{tag('func')}/{tag('e')}")
        assert ''.join(n.text or '' for n in operand.iter(tag('t'))) == "πz/H"

    def test_cases_row_spacing_never_becomes_mathematical_text(self) -> None:
        fragment = latex_to_omml(r"\begin{cases} x & x>0 \\[4pt] 0 & x\le 0 \end{cases}")
        assert "4pt" not in math_text(fragment)
        assert math_text(fragment) == "xx>00x≤0"

    def test_structural_controls_do_not_force_italic_operators(self) -> None:
        assert "<w:i" not in latex_to_omml(r"\frac{\mathrm{Re}}{2}")

    def test_run_properties_helper_matches_what_the_compiler_emits(self) -> None:
        """Prose runs adjacent to inline math have to use the same ``w:rPr`` or the size visibly jumps."""
        assert run_properties() in latex_to_omml("x")

    def test_every_symbol_compiles_and_survives_xml_escaping(self) -> None:
        """``&``, ``<`` and ``>`` in the symbol table must be escaped, or Word refuses to open the file."""
        for name, glyph in SYMBOLS.items():
            fragment = latex_to_omml(f"\\{name}")
            assert math_text(fragment) == glyph, f"\\{name} did not round-trip"

    def test_ampersand_symbol_is_escaped_rather_than_emitted_raw(self) -> None:
        assert "&amp;" in latex_to_omml("\\&")

    def test_spaces_are_preserved_so_operators_do_not_collide(self) -> None:
        """``xml:space="preserve"`` is required; without it Word collapses the padding around ``→``."""
        assert 'xml:space="preserve"' in latex_to_omml("x")


# --------------------------------------------------------------------------- #
# Each construct emits the element Word expects
# --------------------------------------------------------------------------- #


class TestStructures:
    def test_fraction_emits_a_bar_fraction_with_numerator_and_denominator(self) -> None:
        fragment = latex_to_omml(r"\frac{a}{b}")
        assert count(fragment, "f") == 1
        assert count(fragment, "num") == 1
        assert count(fragment, "den") == 1
        assert math_text(fragment) == "ab"

    def test_binom_suppresses_the_fraction_bar(self) -> None:
        fragment = latex_to_omml(r"\binom{n}{k}")
        type_node = parse(fragment).find(f".//{tag('type')}")
        assert type_node is not None
        assert type_node.get(f"{{{M}}}val") == "noBar"

    def test_sfrac_renders_linearly_for_inline_use(self) -> None:
        type_node = parse(latex_to_omml(r"\sfrac{a}{b}")).find(f".//{tag('type')}")
        assert type_node is not None
        assert type_node.get(f"{{{M}}}val") == "lin"

    def test_nested_fractions_nest_rather_than_flatten(self) -> None:
        fragment = latex_to_omml(r"\frac{\frac{a}{b}}{c}")
        assert count(fragment, "f") == 2
        outer = parse(fragment).find(f".//{tag('f')}")
        assert outer is not None
        assert outer.find(f"{tag('num')}/{tag('f')}") is not None

    def test_square_root_hides_the_degree_slot(self) -> None:
        """A visible empty degree box is the most common artefact of hand-written radical XML."""
        fragment = latex_to_omml(r"\sqrt{2}")
        assert count(fragment, "rad") == 1
        hide = parse(fragment).find(f".//{tag('degHide')}")
        assert hide is not None
        assert hide.get(f"{{{M}}}val") == "1"

    def test_nth_root_shows_the_degree(self) -> None:
        fragment = latex_to_omml(r"\sqrt[3]{x}")
        assert parse(fragment).find(f".//{tag('degHide')}") is None
        assert math_text(fragment) == "3x"

    def test_subscript_emits_ssub(self) -> None:
        fragment = latex_to_omml("T_i")
        assert count(fragment, "sSub") == 1
        assert count(fragment, "sSubSup") == 0

    def test_superscript_emits_ssup(self) -> None:
        assert count(latex_to_omml("x^2"), "sSup") == 1

    @pytest.mark.parametrize("source", ["x_i^2", "x^2_i"])
    def test_both_script_orders_give_one_combined_wrapper(self, source: str) -> None:
        """The defect this guards against renders ``x`` with a subscript whose own superscript is 2.

        Two nested single-script wrappers are well-formed XML and open without complaint in Word, so
        only an element count catches it.
        """
        fragment = latex_to_omml(source)
        assert count(fragment, "sSubSup") == 1
        assert count(fragment, "sSub") == 0
        assert count(fragment, "sSup") == 0

    def test_a_script_takes_one_character_unless_braced(self) -> None:
        """``x^12`` is ``x`` to the first power followed by 2, as in LaTeX itself."""
        assert count(latex_to_omml("x^12"), "sSup") == 1
        assert math_text(latex_to_omml("x^12")) == "x12"

    def test_braced_script_takes_the_whole_group(self) -> None:
        fragment = latex_to_omml("k_{\\mathrm{eff}}")
        assert math_text(fragment) == "keff"

    def test_prescript_places_scripts_on_the_left_for_nuclide_notation(self) -> None:
        fragment = latex_to_omml(r"\prescript{92}{235}{U}")
        assert count(fragment, "sPre") == 1
        assert math_text(fragment) == "92235U"

    def test_nary_sum_stacks_its_limits(self) -> None:
        fragment = latex_to_omml(r"\sum_{i=1}^{N} x_i")
        assert count(fragment, "nary") == 1
        location = parse(fragment).find(f".//{tag('limLoc')}")
        assert location is not None
        assert location.get(f"{{{M}}}val") == "undOvr"

    def test_nary_integral_places_its_limits_to_the_side(self) -> None:
        location = parse(latex_to_omml(r"\int_0^1 f")).find(f".//{tag('limLoc')}")
        assert location is not None
        assert location.get(f"{{{M}}}val") == "subSup"

    def test_a_bare_nary_hides_both_empty_limit_boxes(self) -> None:
        fragment = latex_to_omml(r"\int f")
        assert parse(fragment).find(f".//{tag('subHide')}") is not None
        assert parse(fragment).find(f".//{tag('supHide')}") is not None

    def test_a_one_sided_nary_hides_only_the_unused_box(self) -> None:
        fragment = latex_to_omml(r"\sum_i x")
        assert parse(fragment).find(f".//{tag('subHide')}") is None
        assert parse(fragment).find(f".//{tag('supHide')}") is not None

    def test_left_right_emits_auto_sized_delimiters(self) -> None:
        fragment = latex_to_omml(r"\left( \frac{a}{b} \right)")
        assert count(fragment, "d") == 1

    def test_non_parenthesis_delimiters_are_declared_explicitly(self) -> None:
        """``m:d`` defaults to parentheses, so only other delimiters need ``m:begChr``/``m:endChr``."""
        fragment = latex_to_omml(r"\left[ x \right]")
        beginning = parse(fragment).find(f".//{tag('begChr')}")
        end = parse(fragment).find(f".//{tag('endChr')}")
        assert beginning is not None and beginning.get(f"{{{M}}}val") == "["
        assert end is not None and end.get(f"{{{M}}}val") == "]"

    def test_parentheses_rely_on_the_default_and_emit_no_delimiter_characters(self) -> None:
        fragment = latex_to_omml(r"\left( x \right)")
        assert parse(fragment).find(f".//{tag('begChr')}") is None
        assert parse(fragment).find(f".//{tag('endChr')}") is None

    def test_a_dot_delimiter_is_invisible(self) -> None:
        """``\\left. x \\right|`` is the evaluation bar; the left side must not draw anything."""
        fragment = latex_to_omml(r"\left. x \right|")
        beginning = parse(fragment).find(f".//{tag('begChr')}")
        assert beginning is not None
        assert beginning.get(f"{{{M}}}val") == ""

    def test_pmatrix_wraps_a_matrix_in_parentheses(self) -> None:
        fragment = latex_to_omml(r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}")
        assert count(fragment, "m") == 1
        assert count(fragment, "mr") == 2
        assert math_text(fragment) == "abcd"

    def test_matrix_column_count_matches_the_widest_row(self) -> None:
        fragment = latex_to_omml(r"\begin{bmatrix} a & b & c \\ d & e & f \end{bmatrix}")
        column_count = parse(fragment).find(f".//{tag('count')}")
        assert column_count is not None
        assert column_count.get(f"{{{M}}}val") == "3"

    def test_cases_opens_a_brace_and_leaves_the_right_side_open(self) -> None:
        fragment = latex_to_omml(r"\begin{cases} 1 & x > 0 \\ 0 & x \leq 0 \end{cases}")
        beginning = parse(fragment).find(f".//{tag('begChr')}")
        end = parse(fragment).find(f".//{tag('endChr')}")
        assert beginning is not None and beginning.get(f"{{{M}}}val") == "{"
        assert end is not None and end.get(f"{{{M}}}val") == ""

    def test_aligned_becomes_a_matrix_with_aligned_columns(self) -> None:
        fragment = latex_to_omml(r"\begin{aligned} a &= b \\ c &= d \end{aligned}")
        assert count(fragment, "m") == 1
        root = parse(fragment)
        array = root.find(f".//{tag('m')}")
        assert array is not None
        assert len(array.findall(tag("mr"))) == 2

    def test_accents_attach_a_combining_mark(self) -> None:
        fragment = latex_to_omml(r"\dot{m}")
        assert count(fragment, "acc") == 1
        character = parse(fragment).find(f".//{tag('chr')}")
        assert character is not None
        assert character.get(f"{{{M}}}val") == "\u0307"

    def test_overline_and_underline_choose_the_bar_position(self) -> None:
        top = parse(latex_to_omml(r"\overline{T}")).find(f".//{tag('pos')}")
        bottom = parse(latex_to_omml(r"\underline{T}")).find(f".//{tag('pos')}")
        assert top is not None and top.get(f"{{{M}}}val") == "top"
        assert bottom is not None and bottom.get(f"{{{M}}}val") == "bot"

    def test_function_names_use_mfunc_so_word_applies_function_spacing(self) -> None:
        fragment = latex_to_omml(r"\exp(-x)")
        assert count(fragment, "func") == 1
        assert math_text(fragment) == "exp-x"

    def test_function_names_are_upright(self) -> None:
        """An italic ``exp`` reads as the product of three variables."""
        fragment = latex_to_omml(r"\ln x")
        name = parse(fragment).find(f".//{tag('fName')}")
        assert name is not None
        assert name.find(f".//{tag('nor')}") is not None

    def test_limit_operators_stack_their_condition_underneath(self) -> None:
        fragment = latex_to_omml(r"\lim_{t \to \infty} T")
        assert count(fragment, "limLow") == 1
        assert math_text(fragment) == "limt→∞T"


# --------------------------------------------------------------------------- #
# Upright versus italic
# --------------------------------------------------------------------------- #


class TestTypeface:
    def test_mathrm_forces_upright(self) -> None:
        assert parse(latex_to_omml(r"\mathrm{Nu}")).find(f".//{tag('nor')}") is not None

    def test_text_forces_upright(self) -> None:
        assert parse(latex_to_omml(r"\text{salt}")).find(f".//{tag('nor')}") is not None

    def test_a_plain_variable_carries_no_upright_override(self) -> None:
        """Word italicises a lone Latin letter by default, which is the ISO 80000-2 convention."""
        assert parse(latex_to_omml("T")).find(f".//{tag('nor')}") is None

    def test_greek_letters_are_left_to_words_default_like_the_template(self) -> None:
        """``ART_MSR_M3_FY25.docx`` carries no ``m:nor`` on any of its 559 math runs.

        Forcing Greek upright here would make every generated ``β`` and ``λ`` visibly differ from the
        hand-typed ones already in the template's equations.
        """
        assert parse(latex_to_omml(r"\beta_{\mathrm{eff}}")).findall(f".//{tag('nor')}") != []
        beta_only = parse(latex_to_omml(r"\beta"))
        assert beta_only.find(f".//{tag('nor')}") is None

    def test_bold_sets_the_style_attribute(self) -> None:
        fragment = latex_to_omml(r"\mathbf{v}")
        style = parse(fragment).find(f".//{tag('sty')}")
        assert style is not None
        assert style.get(f"{{{M}}}val") == "b"

    def test_multi_letter_text_stays_in_one_run(self) -> None:
        """One run per identifier keeps Word's equation editor from breaking ``eff`` into three boxes."""
        root = parse(latex_to_omml(r"\mathrm{eff}"))
        assert [node.text for node in root.iter(tag("t"))] == ["eff"]


# --------------------------------------------------------------------------- #
# Refusal to guess
# --------------------------------------------------------------------------- #


class TestRejection:
    """Every case here would otherwise produce a wrong-but-openable document.

    That is the failure this compiler exists to make impossible, so each one is checked individually
    rather than trusting a single catch-all.
    """

    def test_unknown_command_raises_and_names_itself(self) -> None:
        with pytest.raises(OmmlError, match=r"unknown command"):
            latex_to_omml(r"\rho \unknowncmd c")

    def test_empty_source_raises(self) -> None:
        with pytest.raises(OmmlError, match="empty"):
            latex_to_omml("   ")

    def test_unbalanced_open_brace_raises(self) -> None:
        with pytest.raises(OmmlError):
            latex_to_omml(r"\frac{a}{b")

    def test_stray_close_brace_raises(self) -> None:
        with pytest.raises(OmmlError):
            latex_to_omml("a}b")

    def test_left_without_right_raises(self) -> None:
        with pytest.raises(OmmlError, match=r"\\right"):
            latex_to_omml(r"\left( x")

    def test_right_without_left_raises(self) -> None:
        with pytest.raises(OmmlError, match=r"no matching"):
            latex_to_omml(r"x \right)")

    def test_mismatched_environment_names_raise(self) -> None:
        with pytest.raises(OmmlError, match="closed by"):
            latex_to_omml(r"\begin{pmatrix} a \end{bmatrix}")

    def test_unknown_environment_raises(self) -> None:
        with pytest.raises(OmmlError, match="unknown environment"):
            latex_to_omml(r"\begin{tikzpicture} x \end{tikzpicture}")

    def test_unterminated_environment_raises(self) -> None:
        with pytest.raises(OmmlError, match="unterminated environment"):
            latex_to_omml(r"\begin{aligned} a &= b")

    def test_script_with_no_base_raises(self) -> None:
        with pytest.raises(OmmlError, match="nothing to attach"):
            latex_to_omml("^2")

    def test_two_subscripts_on_one_base_raise(self) -> None:
        """``x_i_j`` is ambiguous in LaTeX too; guessing a nesting order would be a silent choice."""
        with pytest.raises(OmmlError, match="two subscripts"):
            latex_to_omml("x_i_j")

    def test_missing_fraction_argument_raises(self) -> None:
        with pytest.raises(OmmlError):
            latex_to_omml(r"\frac{a}")

    def test_trailing_backslash_raises(self) -> None:
        with pytest.raises(OmmlError, match="trailing backslash"):
            latex_to_omml("x \\")

    def test_a_command_not_permitted_inside_text_raises(self) -> None:
        with pytest.raises(OmmlError, match="not allowed inside a text argument"):
            latex_to_omml(r"\mathrm{\frac{a}{b}}")


# --------------------------------------------------------------------------- #
# Equations the report actually contains
# --------------------------------------------------------------------------- #


class TestReportEquations:
    """End-to-end checks on real equations, including one the template already contains.

    Compiling the template's own Equation (1) is the closest thing available to a fidelity benchmark:
    if the compiler can reproduce an equation a human typed in Word for this exact document series, the
    output belongs in the same file.
    """

    def test_template_equation_one_round_trips(self) -> None:
        """``M → M^{z+} + z e^-``, the corrosion half-reaction on the template's first equation line."""
        fragment = latex_to_omml(r"\mathrm{M} \to \mathrm{M}^{z+} + z\mathrm{e}^{-}")
        assert math_text(fragment) == "M→Mz++ze-"
        assert count(fragment, "sSup") == 2

    @pytest.mark.parametrize(
        ("name", "latex"),
        [
            (
                "point kinetics power",
                r"\frac{dP}{dt} = \frac{\rho(t) - \beta_{\mathrm{eff}}}{\Lambda} P(t)"
                r" + \sum_{i=1}^{6} \lambda_i C_i(t)",
            ),
            (
                "circulating precursor balance",
                r"\frac{dC_i}{dt} = \frac{\beta_i}{\Lambda} P(t) - \lambda_i C_i(t)"
                r" - \frac{C_i(t)}{\tau_{\mathrm{c}}} + \frac{C_i(t - \tau_{\mathrm{l}})}{\tau_{\mathrm{c}}}"
                r" e^{-\lambda_i \tau_{\mathrm{l}}}",
            ),
            ("inhour equation", r"\rho = \Lambda \omega + \sum_{i=1}^{6} \frac{\beta_i \omega}{\omega + \lambda_i}"),
            (
                "salt energy balance",
                r"\rho c_p V \frac{dT}{dt} = \dot{m} c_p \left( T_{\mathrm{in}} - T_{\mathrm{out}} \right)"
                r" + \dot{Q} - UA \left( T - T_{\mathrm{w}} \right)",
            ),
            ("Dittus-Boelter", r"\mathrm{Nu} = 0.023\, \mathrm{Re}^{0.8} \mathrm{Pr}^{0.4}"),
            ("Hausen laminar", r"\mathrm{Nu} = 3.66 + \frac{0.0668\, \mathrm{Gz}}{1 + 0.04\, \mathrm{Gz}^{2/3}}"),
            (
                "Arrhenius viscosity",
                r"\mu(T) = \mu_0 \exp\left( \frac{E_{\mathrm{a}}}{R T} \right)",
            ),
            ("Darcy-Weisbach", r"\Delta p = f \frac{L}{D} \frac{\rho u^2}{2}"),
            (
                "six-factor formula",
                r"k_{\mathrm{eff}} = \eta f p \varepsilon P_{\mathrm{FNL}} P_{\mathrm{TNL}}",
            ),
            (
                "Doppler feedback",
                r"\rho_{\mathrm{D}} = \alpha_{\mathrm{f}} \left( T_{\mathrm{f}} - T_{\mathrm{f},0} \right)",
            ),
            (
                "decay heat",
                r"\frac{\dot{Q}_{\mathrm{d}}(t)}{P_0} = \sum_{j} a_j e^{-\lambda_j t}",
            ),
            (
                "PI controller with anti-windup",
                r"u(t) = K_{\mathrm{p}} e(t) + K_{\mathrm{i}} \int_{0}^{t} e(\tau)\, \mathrm{d}\tau",
            ),
            (
                "Nernst-Planck flux",
                r"\mathbf{N}_i = -D_i \nabla c_i - \frac{z_i F}{R T} D_i c_i \nabla \phi + c_i \mathbf{u}",
            ),
            (
                "Butler-Volmer current",
                r"j = j_0 \left[ \exp\left( \frac{\alpha_{\mathrm{a}} z F \eta}{R T} \right)"
                r" - \exp\left( -\frac{\alpha_{\mathrm{c}} z F \eta}{R T} \right) \right]",
            ),
            (
                "backward Euler residual",
                r"\mathbf{r}\left( \mathbf{y}^{n+1} \right) = \mathbf{y}^{n+1} - \mathbf{y}^{n}"
                r" - \Delta t\, \mathbf{f}\left( t^{n+1}, \mathbf{y}^{n+1} \right)",
            ),
            (
                "matrix precursor system",
                r"\left( \lambda_i \mathbf{I} - \mathbf{A} \right) \mathbf{C}_i"
                r" = \frac{\beta_i}{\Lambda} \mathbf{P}",
            ),
            (
                "piecewise trip logic",
                r"s(t) = \begin{cases} 1 & T > T_{\mathrm{trip}} \\ 0 & \mathrm{otherwise} \end{cases}",
            ),
            (
                "heat exchanger effectiveness",
                r"\epsilon = \frac{1 - \exp\left[ -\mathrm{NTU} \left( 1 - C_{\mathrm{r}} \right) \right]}"
                r"{1 - C_{\mathrm{r}} \exp\left[ -\mathrm{NTU} \left( 1 - C_{\mathrm{r}} \right) \right]}",
            ),
            (
                "uncertainty propagation",
                r"\sigma_y^2 = \sum_{k} \left( \frac{\partial y}{\partial x_k} \right)^2 \sigma_{x_k}^2",
            ),
            (
                "aligned derivation",
                r"\begin{aligned} \Lambda &= \frac{1}{v \Sigma_{\mathrm{a}}} \\"
                r" \beta_{\mathrm{eff}} &= \sum_{i=1}^{6} \beta_i \end{aligned}",
            ),
        ],
    )
    def test_representative_report_equation_compiles_to_valid_omml(self, name: str, latex: str) -> None:
        fragment = latex_to_omml(latex)
        root = parse(fragment)
        assert next(iter(root)).tag == tag("oMath"), name
        assert root.find(f".//{tag('t')}") is not None, f"{name} produced no visible text"

    def test_a_long_equation_produces_no_empty_text_runs(self) -> None:
        """An empty ``m:t`` is how a dropped argument manifests: Word draws a placeholder box."""
        fragment = latex_to_omml(
            r"\frac{\partial}{\partial t} \left( \rho h \right) + \nabla \cdot"
            r" \left( \rho \mathbf{u} h \right) = \nabla \cdot \left( k \nabla T \right) + \dot{q}"
        )
        texts = [node.text for node in parse(fragment).iter(tag("t"))]
        assert texts
        assert all(text for text in texts), "an argument was dropped during compilation"
