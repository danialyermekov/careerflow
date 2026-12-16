"""Recommendation orchestration, with plain data in and plain data out."""
from time import monotonic, perf_counter
from typing import Any
from uuid import uuid4

from application import market_profiles
from application.runtime import Runtime
from application.vacancy_matches import canonical_skills
from domain.ranking import (
    DEMAND_MARKET_SHARE_COEF, DEMAND_TREND_COEF, LIVE_MARKET_COEF, LIVE_SKILL_COEF, SKILL_MATCHER_COEF,
    get_top_profession,
)
from infrastructure import database


class RecommendationService:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    def recommend(self, profile: dict[str, Any]) -> dict[str, Any]:
        result, _ = self.recommend_timed(profile)
        return result

    def recommend_timed(self, profile: dict[str, Any]) -> tuple[dict[str, Any], dict[str, float]]:
        t_warmup = perf_counter()
        llm = self.runtime.get('llm')
        market = self.runtime.get('market')
        warmup_ms = (perf_counter() - t_warmup) * 1000.0

        skills = profile['skills']
        lang = profile['lang']

        t_market = perf_counter()
        profiles = market.get()
        market_ms = (perf_counter() - t_market) * 1000.0

        if profiles and len(profiles) >= 2:
            t_ranking = perf_counter()
            known = canonical_skills(skills)
            skill_scores = {name: market_profiles.fit(item, known) for name, item in profiles.items()}
            demand_scores = market_profiles.demand(profiles)
            weights = {'skill_matcher': LIVE_SKILL_COEF, 'demand_market_share': LIVE_MARKET_COEF}
            top, final_scores, top_2 = get_top_profession(skill_scores, demand_scores, LIVE_SKILL_COEF, 0, LIVE_MARKET_COEF)
            ranking_ms = (perf_counter() - t_ranking) * 1000.0

            t_courses = perf_counter()
            summaries = self._live_roadmaps(profiles, known, lang)
            roadmap, full = summaries[top]['roadmap_with_courses'], summaries[top]['full']
            courses_ms = (perf_counter() - t_courses) * 1000.0
        else:
            t_fallback_warmup = perf_counter()
            matcher = self.runtime.get('skill_matcher')
            demand = self.runtime.get('demand')
            courses = self.runtime.get('course_finder')
            warmup_ms += (perf_counter() - t_fallback_warmup) * 1000.0

            t_ranking = perf_counter()
            skill_scores = matcher.get_scores(skills)
            demand_scores = demand.get_scores()
            weights = {'skill_matcher': SKILL_MATCHER_COEF, 'demand_trend': DEMAND_TREND_COEF,
                       'demand_market_share': DEMAND_MARKET_SHARE_COEF}
            top, final_scores, top_2 = get_top_profession(skill_scores, demand_scores)
            ranking_ms = (perf_counter() - t_ranking) * 1000.0

            t_courses = perf_counter()
            roadmap, full = courses.get_roadmap_with_courses(profession=top, student_skills=skills, lang=lang)
            summaries = (courses.get_gap_summary_for_all(skills, lang=lang)
                         if hasattr(courses, 'get_gap_summary_for_all')
                         else {top: {'full': full, 'gap': {}, 'roadmap_with_courses': roadmap}})
            courses_ms = (perf_counter() - t_courses) * 1000.0

        t_context = perf_counter()
        context = llm.build_context(skills=skills, top_profession=top, alternative_profession=top_2[1],
                                   final_scores=final_scores, skill_scores=skill_scores,
                                   demand_scores=demand_scores, roadmap_with_courses=roadmap)
        ranking_ms += (perf_counter() - t_context) * 1000.0

        result = {
            'top_profession': top, 'session_id': str(uuid4()), 'alternative_profession': top_2[1],
            'final_scores': final_scores, 'skill_scores': skill_scores, 'demand_scores': demand_scores,
            'scoring_weights': weights,
            'roadmap_with_courses': roadmap,
            'full_roadmap': full, 'roadmaps_by_profession': summaries, 'context': context,
            '_formData': profile,
        }
        timings = {
            'warmup': warmup_ms,
            'market': market_ms,
            'ranking': ranking_ms,
            'courses': courses_ms,
        }
        return result, timings

    def _live_roadmaps(self, profiles: dict, known: set[str], lang: str) -> dict[str, dict]:
        """Each offered profession's roadmap, reading precomputed courses from DB and filling misses lazily."""
        plans = {name: market_profiles.roadmap(item, known) for name, item in profiles.items()}
        missing_skills: list[str] = []
        seen: set[str] = set()
        for plan in plans.values():
            for category_skills in plan['gap'].values():
                for skill in category_skills:
                    if skill not in seen:
                        seen.add(skill)
                        missing_skills.append(skill)

        now_mono = monotonic()
        retry_at = getattr(self.runtime, 'skill_courses_retry_at', 0.0)
        stored = database.get_skill_courses(missing_skills, lang) if now_mono >= retry_at else None
        if stored is None and now_mono >= retry_at:
            self.runtime.skill_courses_retry_at = now_mono + 60.0
        found = dict(stored or {})
        unmatched = [skill for skill in missing_skills if skill not in found]
        if unmatched:
            # The course catalog is loaded only on demand. When it is already in memory a lookup is quick;
            # otherwise answer now without these courses and find them in the background.
            finder = self.runtime.instances.get('course_finder')
            if finder is not None:
                computed = {skill: finder.find_courses(skill, lang) for skill in unmatched}
                found.update(computed)
                if stored is not None:
                    database.upsert_skill_courses([(skill, lang, computed[skill]) for skill in unmatched])
            else:
                self.runtime.fill_courses_in_background(unmatched, lang, store=stored is not None)

        summaries = {}
        for name, plan in plans.items():
            with_courses = {
                category: {skill: {'courses': found.get(skill, [])} for skill in missing}
                for category, missing in plan['gap'].items()
            }
            summaries[name] = {**plan, 'roadmap_with_courses': with_courses}
        return summaries
