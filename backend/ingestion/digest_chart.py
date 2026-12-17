"""The picture sent with the weekly Telegram digest: open vacancies by day and the skills asked for most.

A static PNG, so it has no hover or table view: the axis labels and the values written beside the marks carry
the numbers, and the text message that follows repeats them. One series per panel in one hue, so no legend.
Needs matplotlib, installed with the `digest` extra (only the digest workflow uses it).
"""
import io
from datetime import date

from application.telegram_bot import local_name, skill_label

SKILLS_SHOWN = 8
TREND_MIN_DAYS = 5  # fewer counted days make a line that says nothing; the panel is left out
BLUE = '#257de0'      # categorical slot 1 of the chart palette, on the light surface
BLUE_SOFT = '#cce3fd'  # step 100 of the same ramp, for the area under the line
INK = '#191919'
INK_SOFT = '#666666'
GRID = '#e6e6e6'
SURFACE = '#ffffff'

TEXT = {
    'en': {'title': '{name}: the market this week', 'trend': 'Open vacancies by day',
           'skills': 'Share of open vacancies asking for a skill', 'points': 'pp', 'source': 'careerflow.live · {day}',
           'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')},
    'ru': {'title': '{name}: неделя на рынке', 'trend': 'Открытые вакансии по дням',
           'skills': 'Доля открытых вакансий, где требуют навык', 'points': 'п.п.', 'source': 'careerflow.live · {day}',
           'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек')},
    'kk': {'title': '{name}: нарықтағы апта', 'trend': 'Күн бойынша ашық бос орындар',
           'skills': 'Дағдыны талап ететін ашық бос орындар үлесі', 'points': 'п.п.', 'source': 'careerflow.live · {day}',
           'months': ('қаң', 'ақп', 'нау', 'сәу', 'мам', 'мау', 'шіл', 'там', 'қыр', 'қаз', 'қар', 'жел')},
}


def _day(value: date, lang: str) -> str:
    return f'{value.day} {TEXT[lang]["months"][value.month - 1]}'


def _count(value: float) -> str:
    return f'{round(value):,}'.replace(',', ' ')


def render(profession: str, lang: str, month: list[dict], skills: list[dict], updated: date | None = None) -> bytes | None:
    """PNG bytes, or None when there is nothing to draw. `month`: build()['series'] over 30 days; `skills`:
    build()['skills'] over the last 7 days (share on the last day and its change); `updated`: the data's last day."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    text = TEXT[lang]
    points = [point for point in month if not point.get('reconstructed')]
    trend = len(points) >= TREND_MIN_DAYS
    skills = skills[:SKILLS_SHOWN]
    if not trend and not skills:
        return None
    panels = trend + bool(skills)
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11, 'text.color': INK, 'axes.labelcolor': INK_SOFT,
                         'xtick.color': INK_SOFT, 'ytick.color': INK_SOFT, 'axes.edgecolor': GRID})
    heights = ([3.2] if trend else []) + ([0.42 * len(skills) + 0.9] if skills else [])
    figure, axes = plt.subplots(panels, 1, figsize=(8, sum(heights) + 1.0), dpi=150, facecolor=SURFACE,
                                gridspec_kw={'height_ratios': heights}, squeeze=False)
    axes = list(axes[:, 0])
    figure.text(0.04, 1 - 0.32 / (sum(heights) + 1.0), text['title'].format(name=local_name(profession, lang)), ha='left',
                fontsize=16, fontweight='bold', color=INK)
    last = updated or max((point['day'] for point in month), default=None)
    if last:
        figure.text(0.04, 0.012, text['source'].format(day=_day(last, lang)), color=INK_SOFT, fontsize=9)

    if trend:
        axis = axes.pop(0)
        days = list(range(len(points)))
        values = [point['open'] for point in points]
        axis.fill_between(days, values, color=BLUE_SOFT, linewidth=0)
        axis.plot(days, values, color=BLUE, linewidth=2)
        axis.plot(days[-1], values[-1], 'o', color=BLUE, markersize=7, markeredgecolor=SURFACE, markeredgewidth=2)
        axis.annotate(_count(values[-1]), (days[-1], values[-1]), xytext=(0, 9), textcoords='offset points',
                      ha='center', fontsize=12, fontweight='bold', color=INK)
        axis.set_title(text['trend'], loc='left', fontsize=11, color=INK_SOFT, pad=10)
        axis.set_ylim(0, max(values) * 1.25)
        axis.yaxis.set_major_locator(MaxNLocator(4, integer=True))
        axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _count(value)))
        ticks = sorted({0, len(points) // 2, len(points) - 1})
        axis.set_xticks(ticks, [_day(points[index]['day'], lang) for index in ticks])
        axis.set_xlim(-0.5, len(points) - 0.5)
        axis.grid(axis='y', color=GRID, linewidth=0.8)
        axis.set_axisbelow(True)
        axis.tick_params(length=0)
        for side in ('top', 'right', 'left'):
            axis.spines[side].set_visible(False)

    if skills:
        axis = axes.pop(0)
        names = [skill_label(row['skill']) for row in skills][::-1]
        shares = [row['share'] * 100 for row in skills][::-1]
        changes = [row.get('change', 0) * 100 for row in skills][::-1]
        axis.barh(names, shares, height=0.62, color=BLUE)
        top = max(shares)
        for index, (share, change) in enumerate(zip(shares, changes)):
            label = f'{round(share)}%'
            if round(change) >= 1:
                label += f'  +{round(change)} {text["points"]}'
            axis.text(share + top * 0.015, index, label, va='center', fontsize=10, color=INK)
        axis.set_title(text['skills'], loc='left', fontsize=11, color=INK_SOFT, pad=10)
        axis.set_xlim(0, top * 1.35)
        axis.set_xticks([])
        axis.tick_params(length=0, labelsize=11, labelcolor=INK)
        for side in ('top', 'right', 'bottom', 'left'):
            axis.spines[side].set_visible(False)

    top = 1 - 0.55 / (sum(heights) + 1.0)
    figure.tight_layout(rect=(0.02, 0.035, 0.98, top), h_pad=2.2)
    buffer = io.BytesIO()
    figure.savefig(buffer, format='png', facecolor=SURFACE)
    plt.close(figure)
    return buffer.getvalue()
