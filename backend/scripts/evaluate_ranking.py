"""Compare profession-ranking approaches on collected vacancies.

Each test case is one vacancy: a random part of its required skills stands in for a candidate's partial
profile, and its own profession is the label. Profession profiles are rebuilt without that vacancy, so it
cannot vouch for itself. Labels say whose skills these are, so any demand weight can only lower the scores:
the demand sweep shows what each share of weight costs, not whether demand is right.

    uv run python scripts/evaluate_ranking.py vacancies.json  # rows with "profession" and "skills"
    uv run python scripts/evaluate_ranking.py --db            # the last 30 days from DATABASE_URL
"""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from application.market_profiles import (  # noqa: E402
    MIN_JOBS, PROFILE_TOP, RELATED_MIN_SHARE, ProfessionProfile, fit,
)
from application.vacancy_matches import ALMOST_MAX_MISSING, MARKET_MIN_SHARE, MIN_JOB_SKILLS, READY_MAX_MISSING  # noqa: E402
from domain.ranking import LIVE_MARKET_COEF, get_top_profession  # noqa: E402

LEGACY_PROFESSIONS = ('Business Analyst', 'Cloud Engineer', 'Data Analyst', 'Data Engineer', 'Data Scientist',
                      'Machine Learning Engineer', 'Software Engineer')
CASES_PER_PROFESSION = 150
MIN_CASE_SKILLS = 3  # vacancies with fewer recognised skills leave nothing to hide
KEEP_SHARES = (0.3, 0.5, 0.8)
MAIN_KEEP = 0.5
DEMAND_WEIGHTS = (0.0, 0.05, 0.1, 0.15, 0.2, 0.3)
SMALL_SAMPLE = 30  # the 60/20/20 proposal scales its skill terms by n / 30 below this many vacancies

Scorer = Callable[['Market', set[str], str | None], dict[str, float]]


class Market:
    """Skill counts per profession, from which a profile can be rebuilt without one vacancy."""

    def __init__(self, rows: list[dict], min_jobs: int = MIN_JOBS) -> None:
        jobs: dict[str, list[frozenset[str]]] = defaultdict(list)
        for row in rows:
            jobs[row['profession']].append(frozenset(row.get('skills') or ()))
        self.jobs = {name: items for name, items in jobs.items() if len(items) >= min_jobs}
        self.counts = {name: Counter(skill for skills in items for skill in skills) for name, items in self.jobs.items()}
        self._held: tuple[str, frozenset[str]] | None = None
        self._cache: dict[str, ProfessionProfile] = {}

    def hold_out(self, profession: str, skills: frozenset[str]) -> None:
        self._held = (profession, skills)
        self._cache.pop(profession, None)

    def size(self, name: str) -> int:
        return len(self.jobs[name]) - (self._held is not None and self._held[0] == name)

    def profile(self, name: str) -> ProfessionProfile:
        held = self._held is not None and self._held[0] == name
        if held or name not in self._cache:
            counts = self.counts[name] - Counter(self._held[1]) if held and self._held else self.counts[name]
            size = self.size(name)
            shares = sorted(((skill, seen / size) for skill, seen in counts.items() if seen / size >= MARKET_MIN_SHARE),
                            key=lambda item: (-item[1], item[0]))[:PROFILE_TOP]
            top = {skill: round(share, 3) for skill, share in shares}
            related = {skill: round(seen / size, 3) for skill, seen in counts.items() if skill not in top and seen / size >= RELATED_MIN_SHARE}
            profile = ProfessionProfile(name, size, top, related)
            if held:
                return profile
            self._cache[name] = profile
        return self._cache[name]

    def ready_share(self, name: str, known: set[str]) -> float:
        """Share of the profession's vacancies (with enough skills) that miss at most READY_MAX_MISSING."""
        held = self._held[1] if self._held is not None and self._held[0] == name else None
        usable = [skills for skills in self.jobs[name] if len(skills) >= MIN_JOB_SKILLS]
        if held is not None and len(held) >= MIN_JOB_SKILLS:
            usable.remove(held)
        ready = sum(len(skills - known) <= READY_MAX_MISSING for skills in usable)
        return ready / len(usable) if usable else 0.0


def coverage(profile: ProfessionProfile, known: set[str]) -> float:
    total = sum(profile.shares.values())
    return sum(share for skill, share in profile.shares.items() if skill in known) / total if total else 0.0


def current(demand_weight: float = LIVE_MARKET_COEF) -> Scorer:
    """Production ranking: skill fit plus the square root of the vacancy share."""
    def score(market: Market, known: set[str], only: str | None = None) -> dict[str, float]:
        names = _names(market, only)
        total = sum(market.size(name) for name in names)
        demand = {name: {'market_share': market.size(name) / total, 'market_signal': (market.size(name) / total) ** 0.5}
                  for name in names}
        skills = {name: fit(market.profile(name), known) for name in names}
        return get_top_profession(skills, demand, 1 - demand_weight, 0, demand_weight)[1]
    return score


def coverage_only(market: Market, known: set[str], only: str | None = None) -> dict[str, float]:
    return {name: coverage(market.profile(name), known) for name in _names(market, only)}


def proposal(cover: float = 0.6, ready: float = 0.2, size: float = 0.2, skill_fit: bool = False) -> Scorer:
    """Coverage + share of vacancies missing at most one skill + size relative to the largest (default 60/20/20).
    With `skill_fit`, the production skill fit replaces plain coverage."""
    def score(market: Market, known: set[str], only: str | None = None) -> dict[str, float]:
        names = _names(market, only)
        largest = max(market.size(name) for name in names)
        scores = {}
        for name in names:
            penalty = min(1.0, market.size(name) / SMALL_SAMPLE)
            skills = fit(market.profile(name), known) if skill_fit else coverage(market.profile(name), known)
            scores[name] = (cover * skills * penalty + ready * market.ready_share(name, known) * penalty
                            + size * market.size(name) / largest)
        return scores
    return score


def legacy() -> Scorer:
    """The 2023 TF-IDF model with its 2023 demand table (seven professions only)."""
    from infrastructure.ml.demand import DemandService
    from infrastructure.ml.skill_matcher import SkillMatcherService
    matcher, demand = SkillMatcherService(), DemandService().get_scores()

    def score(market: Market, known: set[str], only: str | None = None) -> dict[str, float]:
        return get_top_profession(matcher.get_scores(sorted(known)), demand)[1]
    return score


def _names(market: Market, only: str | None) -> list[str]:
    return [name for name in market.jobs if only != 'legacy' or name in LEGACY_PROFESSIONS]


def make_cases(market: Market, keep: float, seed: int = 42) -> list[tuple[str, frozenset[str], set[str]]]:
    rng = random.Random(seed)
    cases = []
    for name, items in sorted(market.jobs.items()):
        candidates = [skills for skills in items if len(skills) >= MIN_CASE_SKILLS]
        for skills in rng.sample(candidates, min(CASES_PER_PROFESSION, len(candidates))):
            kept = set(rng.sample(sorted(skills), max(1, round(len(skills) * keep))))
            cases.append((name, skills, kept))
    return cases


def evaluate(market: Market, cases, scorer: Scorer, only: str | None = None) -> dict:
    ranks: dict[str, list[int]] = defaultdict(list)
    confusions: Counter[tuple[str, str]] = Counter()
    weak_winners: Counter[str] = Counter()
    for name, skills, known in cases:
        if only == 'legacy' and name not in LEGACY_PROFESSIONS:
            continue
        market.hold_out(name, skills)
        scores = scorer(market, known, only)
        order = sorted(scores, key=lambda item: (-scores[item], item))
        ranks[name].append(order.index(name) + 1)
        if order[0] != name:
            confusions[(name, order[0])] += 1
        if len(known) <= 2:
            weak_winners[order[0]] += 1
    market.hold_out('', frozenset())

    def mean(values):
        return sum(values) / len(values) if values else 0.0
    per = {name: {'top1': mean([r == 1 for r in rs]), 'top3': mean([r <= 3 for r in rs]), 'mrr': mean([1 / r for r in rs]),
                  'cases': len(rs)} for name, rs in ranks.items()}
    weak_total = sum(weak_winners.values())
    return {
        'top1': mean([p['top1'] for p in per.values()]), 'top3': mean([p['top3'] for p in per.values()]),
        'mrr': mean([p['mrr'] for p in per.values()]), 'per': per, 'confusions': confusions.most_common(8),
        'weak_top': weak_winners.most_common(1)[0] if weak_winners else None, 'weak_total': weak_total,
    }


def pct(value: float) -> str:
    return f'{value * 100:.1f}%'


def report(rows: list[dict], source: str) -> str:
    market = Market(rows)
    cases = make_cases(market, MAIN_KEEP)
    approaches = {
        'Current: skill fit 0.85 + √share 0.15': current(),
        'Proposal: coverage 0.6 + ready 0.2 + size 0.2': proposal(),
        'Proposal without size: coverage 0.75 + ready 0.25': proposal(0.75, 0.25, 0),
        'Skill fit 0.75 + ready 0.25': proposal(0.75, 0.25, 0, skill_fit=True),
        'Coverage only': coverage_only,
    }
    results = {label: evaluate(market, cases, scorer) for label, scorer in approaches.items()}
    out = [
        '# Profession ranking evaluation', '',
        f'Data: {source}, {sum(len(v) for v in market.jobs.values())} vacancies in {len(market.jobs)} professions '
        f'with at least {MIN_JOBS} vacancies. Generated {date.today().isoformat()} by `backend/scripts/evaluate_ranking.py`.', '',
        '## Method', '',
        f'- Up to {CASES_PER_PROFESSION} vacancies per profession with at least {MIN_CASE_SKILLS} recognised required skills '
        f'({len(cases)} cases). Each keeps a random {int(MAIN_KEEP * 100)}% of its skills (at least one): a partial profile, '
        'like a beginner who knows part of the stack.',
        '- Profiles are rebuilt without the vacancy under test (leave-one-out).',
        '- Metrics are averaged per profession (macro), so the largest profession does not dominate: top-1, top-3 and '
        'MRR (mean of 1 / rank of the true profession).',
        '- "Weak profiles": cases left with one or two skills; the line shows how often the most common winner wins them.',
        '- The label says whose skills these are. Demand is a product choice, so any demand weight lowers these numbers; '
        'the sweep below prices it.', '',
        '## All professions', '',
        '| Approach | Top-1 | Top-3 | MRR | Most common winner on weak profiles |', '|---|---|---|---|---|',
    ]
    for label, result in results.items():
        weak = result['weak_top']
        weak_text = f'{weak[0]}, {pct(weak[1] / result["weak_total"])} of {result["weak_total"]}' if weak else '—'
        out.append(f'| {label} | {pct(result["top1"])} | {pct(result["top3"])} | {result["mrr"]:.3f} | {weak_text} |')

    out += ['', '## Demand weight sweep (current skill fit, √share)', '', '| Demand weight | Top-1 | Top-3 | MRR |', '|---|---|---|---|']
    for weight in DEMAND_WEIGHTS:
        result = evaluate(market, cases, current(weight))
        out.append(f'| {weight:.2f} | {pct(result["top1"])} | {pct(result["top3"])} | {result["mrr"]:.3f} |')

    out += ['', '## Partial-profile size (current ranking)', '', '| Skills kept | Top-1 | Top-3 | MRR |', '|---|---|---|---|']
    for keep in KEEP_SHARES:
        result = evaluate(market, make_cases(market, keep), current())
        out.append(f'| {int(keep * 100)}% | {pct(result["top1"])} | {pct(result["top3"])} | {result["mrr"]:.3f} |')

    legacy_present = [name for name in LEGACY_PROFESSIONS if name in market.jobs]
    if len(legacy_present) == len(LEGACY_PROFESSIONS):
        out += ['', '## The seven original professions only', '',
                'Ranking among these seven, so the 2023 TF-IDF model can take part.', '',
                '| Approach | Top-1 | Top-3 | MRR |', '|---|---|---|---|']
        for label, scorer in {'Current': current(), 'Proposal': proposal(), 'Coverage only': coverage_only,
                              '2023 TF-IDF + 2023 demand': legacy()}.items():
            result = evaluate(market, cases, scorer, only='legacy')
            out.append(f'| {label} | {pct(result["top1"])} | {pct(result["top3"])} | {result["mrr"]:.3f} |')

    main = results['Current: skill fit 0.85 + √share 0.15']
    out += ['', '## Current ranking by profession', '', '| Profession | Cases | Top-1 | Top-3 | MRR |', '|---|---|---|---|---|']
    for name, per in sorted(main['per'].items(), key=lambda item: -item[1]['top1']):
        out.append(f'| {name} | {per["cases"]} | {pct(per["top1"])} | {pct(per["top3"])} | {per["mrr"]:.3f} |')
    out += ['', 'Most frequent confusions (true → ranked first):', '']
    out += [f'- {true} → {got}: {count}' for (true, got), count in main['confusions']]
    out += ['', f'Ready means at most {READY_MAX_MISSING} missing required skill (the vacancy block uses the same rule; '
            f'"almost" allows {ALMOST_MAX_MISSING}).', '']
    return '\n'.join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('snapshot', nargs='?', help='JSON list of vacancy rows with "profession" and "skills"')
    parser.add_argument('--db', action='store_true', help='read the last 30 days from DATABASE_URL instead')
    parser.add_argument('--out', help='write the Markdown report here instead of printing it')
    args = parser.parse_args()
    if args.db:
        from application.market_profiles import _load_recent
        rows, source = _load_recent(), 'careerflow.vacancies, last 30 days'
    elif args.snapshot:
        rows, source = json.loads(Path(args.snapshot).read_text(encoding='utf-8')), 'a collector snapshot'
    else:
        parser.error('give a snapshot file or --db')
    text = report(rows, source)
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
    else:
        print(text)


if __name__ == '__main__':
    main()
