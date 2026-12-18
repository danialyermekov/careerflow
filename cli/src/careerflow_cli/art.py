"""Monochrome zinc-grey pixel-art logo derived from the CareerFlow CF monogram.

Each character cell renders two vertical pixels with Unicode half-blocks (`▀`), producing
1:1 square pixels in standard terminal fonts.
"""
from rich.style import Style
from rich.text import Text

BG = '#0A0A0B'

# 5-step zinc-grey palette matching CareerFlow's dark monochrome tokens.
SHADES: dict[str, str] = {
    '0': BG,
    '1': '#27272A',
    '2': '#52525B',
    '3': '#A1A1AA',
    '4': '#E4E4E7',
}

# 44x34 pixel matrix sampled directly from the CF monogram (renders as 44 cols x 17 rows).
LOGO_BIG: tuple[str, ...] = (
    '00000000000012334444444443100000000000000000',
    '00000000013444444444444431000000000000000000',
    '00000000344444444444444300000000000000000000',
    '00000014444444444444442000000000000000000000',
    '00000144444444444444420000000000000000000000',
    '00001444444444444444100012344444444444444443',
    '00014444444444444431001344444444444444444441',
    '00044444444442110000014444444444444444444420',
    '00344444444200000000144444444444444444444200',
    '01444444441000000000444444444444444444442000',
    '03444444410000000002444444444444444444310000',
    '04444444200000000004444444333333333221000000',
    '24444443000000000014444210000000000000000000',
    '34444442000000000024430000000000000000000000',
    '34444441000000000024200000000000000000000000',
    '44444440000000000022000012344444444444400000',
    '44444440000000000020001344444444444444200000',
    '44444440000000000000024444444444444444000000',
    '34444441000000000000244444444444444441000000',
    '24444442000000000001444444444444444310000000',
    '14444444000000000003444444444444432000000000',
    '04444444300000000014444444321111000000000000',
    '02444444420000000024444443000000000000000000',
    '01444444443000000034444440000000000000000000',
    '00244444444421000034444430000000000000000000',
    '00034444444444431034444430000000000000000000',
    '00003444444444441034444430000000000000000000',
    '00000344444444441034444430000000000000000000',
    '00000034444444441034444430000000000000000000',
    '00000001344444441034444430000000000000000000',
    '00000000013444441034444430000000000000000000',
    '00000000000012221034444430000000000000000000',
    '00000000000000000034444430000000000000000000',
    '00000000000000000034444430000000000000000000',
)

# Compact 12x10 badge (renders as 12 cols x 5 rows).
LOGO_SMALL: tuple[str, ...] = (
    '002344300000',
    '024442122222',
    '144101444441',
    '341003222210',
    '440001122210',
    '440002444400',
    '242004411000',
    '144314300000',
    '013424300000',
    '000114300000',
)


def render_pixel_grid(grid: tuple[str, ...], bg: str = BG, shades: dict[str, str] | None = None) -> Text:
    """Render a pixel matrix as a Rich Text block using Unicode half-blocks (`▀`)."""
    palette = shades or SHADES
    text = Text()
    height = len(grid)
    width = len(grid[0]) if grid else 0
    for y in range(0, height, 2):
        top_row = grid[y]
        bot_row = grid[y + 1] if y + 1 < height else '0' * width
        for x in range(width):
            top = top_row[x]
            bot = bot_row[x]
            if top == '0' and bot == '0':
                text.append(' ', Style(bgcolor=bg))
            elif top == bot:
                text.append('█', Style(color=palette[top], bgcolor=bg))
            elif top == '0':
                text.append('▄', Style(color=palette[bot], bgcolor=bg))
            elif bot == '0':
                text.append('▀', Style(color=palette[top], bgcolor=bg))
            else:
                text.append('▀', Style(color=palette[top], bgcolor=palette[bot]))
        if y + 2 < height:
            text.append('\n')
    return text


def render_splash_logo(bg: str = BG) -> Text:
    return render_pixel_grid(LOGO_BIG, bg=bg)


def render_small_logo(bg: str = '#111113') -> Text:
    return render_pixel_grid(LOGO_SMALL, bg=bg, shades={**SHADES, '0': bg})
