"""Pixel-art terminal charts built with Unicode Braille (line plots) and block bars.

Zero heavy plotting dependencies: renders cleanly in any modern terminal using CareerFlow's
monochrome zinc palette + green (#16A34A) and amber (#D97706) data accents.
"""
from collections.abc import Sequence
from itertools import pairwise

from rich.text import Text

GREEN = '#16A34A'
GREEN_DIM = '#15803D'
AMBER = '#D97706'
RED = '#EF4444'
TEXT = '#FAFAFA'
TEXT_SOFT = '#A1A1AA'
TEXT_MUTED = '#71717A'
TRACK = '#27272A'

# Braille dot bit masks for a 2x4 sub-pixel cell: (col 0..1, row 0..3) -> bit value.
_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def fmt_count(value: float) -> str:
    return f'{round(value):,}'.replace(',', ' ')


def fmt_money(amount: float, currency: str) -> str:
    return f'{fmt_count(amount)} {currency}'


def fmt_signed(value: int) -> tuple[str, str]:
    if value > 0:
        return f'+{fmt_count(value)}', GREEN
    if value < 0:
        return f'-{fmt_count(-value)}', RED
    return '0', TEXT_MUTED


def skill_label(skill: str) -> str:
    known = {
        'sql': 'SQL', 'aws': 'AWS', 'gcp': 'GCP', 'llm': 'LLM', 'dbt': 'dbt', 'php': 'PHP',
        'c#': 'C#', 'c++': 'C++', 'powerbi': 'Power BI', 'power bi': 'Power BI',
        'react.js': 'React', 'vue.js': 'Vue', 'node.js': 'Node.js', 'postgresql': 'PostgreSQL',
        'javascript': 'JavaScript', 'typescript': 'TypeScript', 'ci/cd': 'CI/CD', 'ios': 'iOS',
        'rest api': 'REST API', 'rag': 'RAG', 'numpy': 'NumPy', 'pytorch': 'PyTorch',
        'tensorflow': 'TensorFlow', 'scikit-learn': 'scikit-learn', 'fastapi': 'FastAPI',
        'graphql': 'GraphQL', 'api': 'API', 'ml': 'ML', 'ai': 'AI', 'nosql': 'NoSQL',
        'html': 'HTML', 'css': 'CSS', 'go': 'Go', 'mysql': 'MySQL', 'etl': 'ETL', 'nlp': 'NLP',
        '1c': '1C', 'bi': 'BI',
    }
    return known.get(skill.lower(), skill[:1].upper() + skill[1:])


def pixel_line_chart(
    points: Sequence[dict],
    *,
    width: int = 44,
    height: int = 7,
    accent: str = GREEN,
) -> Text:
    """Draw a high-resolution Braille pixel area/line chart from market series points."""
    out = Text()
    if not points:
        out.append('No daily series available yet.', style=TEXT_MUTED)
        return out

    values = [int(point.get('open', 0)) for point in points]
    days = [str(point.get('day', '')) for point in points]
    y_min = min(values)
    y_max = max(values)
    # Give a small margin so flat or gently sloping lines look proportional.
    low = max(0, int(y_min * 0.92)) if y_max > y_min else max(0, y_min - 5)
    high = max(low + 1, int(y_max * 1.04) if y_max > y_min else y_max + 5)

    px_w = max(8, width * 2)
    px_h = max(8, height * 4)
    canvas = [[0] * width for _ in range(height)]

    def plot(px: int, py: int) -> None:
        if 0 <= px < px_w and 0 <= py < px_h:
            canvas[py // 4][px // 2] |= _BRAILLE_BITS[py % 4][px % 2]

    def y_to_px(val: float) -> int:
        ratio = (val - low) / (high - low)
        return round((1.0 - max(0.0, min(1.0, ratio))) * (px_h - 1))

    if len(values) == 1:
        py = y_to_px(values[0])
        for px in range(px_w):
            plot(px, py)
    else:
        coords = [(round(i * (px_w - 1) / (len(values) - 1)), y_to_px(v)) for i, v in enumerate(values)]
        for (x0, y0), (x1, y1) in pairwise(coords):
            steps = max(abs(x1 - x0), abs(y1 - y0), 1)
            for s in range(steps + 1):
                px = round(x0 + (x1 - x0) * s / steps)
                py = round(y0 + (y1 - y0) * s / steps)
                plot(px, py)
                # Subtle stippled fill underneath the curve for pixel-chart depth.
                for fy in range(py + 2, px_h, 3):
                    if px % 2 == 0:
                        plot(px, fy)

    label_w = max(len(fmt_count(high)), len(fmt_count(low)), 4)
    for row_idx in range(height):
        if row_idx == 0:
            axis = fmt_count(y_max).rjust(label_w)
        elif row_idx == height - 1:
            axis = fmt_count(y_min).rjust(label_w)
        elif row_idx == height // 2:
            axis = fmt_count((y_max + y_min) / 2).rjust(label_w)
        else:
            axis = ' ' * label_w
        out.append(f'{axis} │', style=TEXT_MUTED)
        line = ''.join(chr(0x2800 + mask) for mask in canvas[row_idx])
        out.append(line, style=accent)
        out.append('\n')

    out.append(' ' * label_w + ' └' + '─' * width + '\n', style=TEXT_MUTED)
    first_day = days[0][5:] if len(days[0]) >= 10 else days[0]
    mid_day = days[len(days) // 2][5:] if len(days[len(days) // 2]) >= 10 else days[len(days) // 2]
    last_day = days[-1][5:] if len(days[-1]) >= 10 else days[-1]
    pad_left = max(1, (width - len(first_day) - len(mid_day) - len(last_day)) // 2)
    pad_right = max(1, width - len(first_day) - len(mid_day) - len(last_day) - pad_left)
    out.append(' ' * (label_w + 2) + first_day + ' ' * pad_left + mid_day + ' ' * pad_right + last_day, style=TEXT_MUTED)
    return out


def pixel_bars(
    items: Sequence[tuple[str, float, str]],
    *,
    label_width: int = 16,
    bar_width: int = 18,
    accent: str = GREEN,
    max_value: float | None = None,
) -> Text:
    """Render compact horizontal pixel bars (`█` filled + `░` track) with right-aligned values."""
    out = Text()
    if not items:
        out.append('No data yet.', style=TEXT_MUTED)
        return out
    top = max_value if max_value is not None else max((val for _, val, _ in items), default=1.0)
    top = top if top > 0 else 1.0
    for idx, (label, value, display) in enumerate(items):
        trimmed = label if len(label) <= label_width else label[:label_width - 1] + '…'
        filled = max(0, min(bar_width, round((value / top) * bar_width)))
        empty = bar_width - filled
        out.append(trimmed.ljust(label_width) + ' ', style=TEXT)
        if filled:
            out.append('█' * filled, style=accent)
        if empty:
            out.append('░' * empty, style=TRACK)
        out.append(f' {display}', style=TEXT_SOFT)
        if idx + 1 < len(items):
            out.append('\n')
    return out
