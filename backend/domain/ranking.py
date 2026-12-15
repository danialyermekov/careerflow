SKILL_MATCHER_COEF = 0.70
DEMAND_TREND_COEF = 0.20
DEMAND_MARKET_SHARE_COEF = 0.10


def get_top_profession(
    skill_scores: dict,
    demand_scores: dict,
    gamma: float = SKILL_MATCHER_COEF,
    beta_trend: float = DEMAND_TREND_COEF,
    beta_market: float = DEMAND_MARKET_SHARE_COEF,
) -> tuple:
    '''Weighted scoring that combines skill-match and demand signals into a ranking of professions.

    Each signal is divided by its largest value across professions (a zero maximum uses 1).
    Returns the top profession, all scores sorted from best to worst, and the top two professions.'''

    skill_max = max(skill_scores.values(), default=0) or 1
    skill_norm = {k: v / skill_max for k, v in skill_scores.items()}

    trend_vals = {k: v['trend_score'] for k, v in demand_scores.items()}
    trend_max = max(trend_vals.values(), default=0) or 1
    trend_norm = {k: v / trend_max for k, v in trend_vals.items()}

    market_vals = {k: v['market_share'] for k, v in demand_scores.items()}
    market_max = max(market_vals.values(), default=0) or 1
    market_norm = {k: v / market_max for k, v in market_vals.items()}

    final_scores = {
        prof: round(
            gamma * skill_norm.get(prof, 0)
            + beta_trend * trend_norm.get(prof, 0)
            + beta_market * market_norm.get(prof, 0),
            4,
        )
        for prof in skill_scores
    }
    final_scores = dict(sorted(final_scores.items(), key=lambda x: x[1], reverse=True))

    top_profession = next(iter(final_scores))
    top_2 = list(final_scores.keys())[:2]
    return top_profession, final_scores, top_2
