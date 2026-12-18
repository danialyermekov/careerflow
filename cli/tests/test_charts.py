from careerflow_cli.art import LOGO_BIG, render_small_logo, render_splash_logo
from careerflow_cli.charts import fmt_count, fmt_signed, pixel_bars, pixel_line_chart, skill_label


def test_splash_and_small_pixel_logos_render_expected_dimensions():
    big = render_splash_logo()
    lines = big.plain.splitlines()
    assert len(lines) == len(LOGO_BIG) // 2
    assert all(len(line) == len(LOGO_BIG[0]) for line in lines)
    assert any(ch in big.plain for ch in ('█', '▀', '▄'))

    small = render_small_logo()
    assert len(small.plain.splitlines()) == 5


def test_pixel_line_chart_and_bars_handle_normal_and_empty_inputs():
    points = [
        {'day': '2026-12-15', 'open': 900},
        {'day': '2026-12-16', 'open': 950},
        {'day': '2026-12-17', 'open': 1200},
    ]
    chart = pixel_line_chart(points, width=20, height=5)
    assert '1 200' in chart.plain and '900' in chart.plain and '12-15' in chart.plain and '12-17' in chart.plain
    assert 'No daily series' in pixel_line_chart([]).plain

    bars = pixel_bars([('Python', 0.5, '50%'), ('SQL', 0.25, '25%')], label_width=10, bar_width=10)
    assert 'Python' in bars.plain and '█' in bars.plain and '░' in bars.plain and '50%' in bars.plain
    assert 'No data' in pixel_bars([]).plain


def test_formatting_helpers():
    assert fmt_count(3439) == '3 439'
    assert fmt_signed(12)[0] == '+12'
    assert fmt_signed(-5)[0] == '-5'
    assert fmt_signed(0)[0] == '0'
    assert skill_label('postgresql') == 'PostgreSQL' and skill_label('python') == 'Python'
