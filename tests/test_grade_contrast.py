"""WCAG 2.x contrast for the small health grades in app.js's renderRow."""
import re

import pytest

from nyceats import paths


def _rules(system):
    """Read the three sheets in page order. Only the colour-scheme media blocks apply here."""
    css = "\n".join((paths.ROOT / "docs" / name).read_text(encoding="utf-8")
                    for name in ("styles.css", "venues.css", "eats.css"))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # These sheets have one level of @media, containing flat rules.
    css = re.sub(r"@media\s*([^{]+)\{((?:[^{}]|\{[^{}]*\})*)\}",
                 lambda m: m[2] if m[1].strip() == f"(prefers-color-scheme: {system})" else "", css)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for selector in selectors.split(","):
            yield selector.strip(), re.findall(r"([\w-]+)\s*:\s*([^;]+)", body)


def _colors(grade, system, override=None):
    roots = {":root"}
    if override:
        roots.add(f':root[data-theme="{override}"]')
    if override != "light":
        roots.add(':root:not([data-theme="light"])')
    rules = list(_rules(system))

    def cascade(selectors):
        # For these selectors, an extra class or data-theme attribute wins, then source order.
        matches = [(s, props) for s, props in rules if s in selectors]
        result = {}
        for _, props in sorted(matches, key=lambda rule: rule[0].count(".") + rule[0].count("[")):
            for key, value in props:
                result["background" if key == "background-color" else key] = value.strip()
        return result

    tokens = cascade(roots)

    def resolve(value):
        variable = re.fullmatch(r"var\((--[\w-]+)\)", value)
        return tokens[variable[1]] if variable else value

    pill = cascade({".pill", ".pill.grade", f".pill.g{grade}"})
    for layer in (pill, cascade({".venueHead"}), cascade({".venue"})):
        background = resolve(layer.get("background", "transparent"))
        if background != "transparent":
            return resolve(pill["color"]), background
    raise AssertionError("No opaque background found on the grade or its card")


def _luminance(color):
    def linear(channel):
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    assert re.fullmatch(r"#[0-9a-fA-F]{6}", color), color
    r, g, b = map(linear, bytes.fromhex(color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("grade", "ABC")
def test_grade_contrast(grade, theme):
    """The .pill.grade and its .venueHead paint no background, so the .venue card's
    --surface shows through, not the page's --paper. Check automatic and forced themes.
    """
    foreground, background = _colors(grade, theme)
    for system in ("light", "dark"):
        assert _colors(grade, system, theme) == (foreground, background)
    low, high = sorted(map(_luminance, (foreground, background)))
    ratio = (high + 0.05) / (low + 0.05)
    assert ratio >= 4.5, f"Grade {grade} in {theme}: {foreground} on {background} is {ratio:.3f}:1"
