"""Whether a remote posting of another country's market (Russia's, on hh.ru) is open to a candidate living in
Kazakhstan. hh has no field for it: the posting's text says it or not.

Read conservatively: the text has to name Kazakhstan, the CIS or "any country", and nothing in it may limit the job
to Russian citizens, tax residents or people in Russia. A posting saying both ("СНГ, но оформление только для
граждан РФ") is not counted.
"""
import re

OPEN = re.compile(r'казахстан\w*|kazakhstan|(?<!\w)(?:снг|cis)(?!\w)|из\s+любой\s+(?:страны|точки)|'
                  r'любой\s+точки\s+(?:мира|планеты|земного\s+шара)|по\s+всему\s+миру|anywhere\s+in\s+the\s+world|'
                  r'(?<!\w)worldwide(?!\w)', re.IGNORECASE)
_RUSSIA = r'(?:рф|россии|российской\s+федерации)(?!\w)'
CLOSED = re.compile(
    rf'гражданств\w*\s+{_RUSSIA}|граждан\w*\s+{_RUSSIA}|резидент\w*\s+{_RUSSIA}|'
    rf'только\s+(?:для\s+)?(?:из\s+|на\s+территории\s+|в\s+|по\s+)?{_RUSSIA}|'
    rf'(?:находиться|проживать|проживающ\w*|находящ\w*|нахождени\w*|работать)\s+(?:\w+\s+){{0,2}}?(?:на\s+территории\s+|в\s+){_RUSSIA}|'
    r'(?:кроме|за\s+исключением|не\s+рассматрива\w*|не\s+подход\w*|не\s+принима\w*)[^.\n]{0,60}'
    r'(?:казахстан|снг|других\s+стран|за\s+пределами|из-за\s+рубежа|нерезидент)|'
    r'(?:except|excluding|not\s+(?:open\s+to|available\s+(?:in|to)))[^.\n]{0,60}(?:kazakhstan|cis)|'
    r'(?:located|based|resid\w*)\s+in\s+russia|russian\s+(?:citizenship|citizens?|tax\s+residen\w*)',
    re.IGNORECASE)


def open_to_kazakhstan(text: str | None) -> bool:
    text = text or ''
    return bool(OPEN.search(text)) and not CLOSED.search(text)
