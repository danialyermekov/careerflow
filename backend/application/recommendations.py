"""Recommendation orchestration, with plain data in and plain data out."""
from typing import Any
from uuid import uuid4

from application import market_profiles
from application.runtime import Runtime
from application.vacancy_matches import canonical_skills
from domain.ranking import (
    DEMAND_MARKET_SHARE_COEF, DEMAND_TREND_COEF, LIVE_MARKET_COEF, LIVE_SKILL_COEF, SKILL_MATCHER_COEF,
    get_top_profession,
)


class RecommendationService:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    def recommend(self, profile: dict[str, Any]) -> dict[str, Any]:
        matcher = self.runtime.get('skill_matcher')
        demand = self.runtime.get('demand')
        courses = self.runtime.get('course_finder')
        llm = self.runtime.get('llm')
        skills = profile['skills']
        lang = profile['lang']
        ranked_skills = matcher.get_user_skills_ranked(skills)
        profiles = self.runtime.get('market').get()
        if profiles and len(profiles) >= 2:
            known = canonical_skills(skills)
            skill_scores = {name: market_profiles.fit(item, known) for name, item in profiles.items()}
            demand_scores = market_profiles.demand(profiles)
            weights = {'skill_matcher': LIVE_SKILL_COEF, 'demand_market_share': LIVE_MARKET_COEF}
            top, final_scores, top_2 = get_top_profession(skill_scores, demand_scores, LIVE_SKILL_COEF, 0, LIVE_MARKET_COEF)
            summaries = self._live_roadmaps(courses, profiles, known, lang)
            roadmap, full = summaries[top]['roadmap_with_courses'], summaries[top]['full']
        else:
            skill_scores = matcher.get_scores(skills)
            demand_scores = demand.get_scores()
            weights = {'skill_matcher': SKILL_MATCHER_COEF, 'demand_trend': DEMAND_TREND_COEF,
                       'demand_market_share': DEMAND_MARKET_SHARE_COEF}
            top, final_scores, top_2 = get_top_profession(skill_scores, demand_scores)
            roadmap, full = courses.get_roadmap_with_courses(profession=top, student_skills=skills, lang=lang)
            summaries = (courses.get_gap_summary_for_all(skills, lang=lang)
                         if hasattr(courses, 'get_gap_summary_for_all')
                         else {top: {'full': full, 'gap': {}, 'roadmap_with_courses': roadmap}})
        context = llm.build_context(skills=skills, top_profession=top, alternative_profession=top_2[1],
                                   final_scores=final_scores, skill_scores=skill_scores,
                                   demand_scores=demand_scores, roadmap_with_courses=roadmap)
        return {
            'top_profession': top, 'session_id': str(uuid4()), 'alternative_profession': top_2[1],
            'final_scores': final_scores, 'skill_scores': skill_scores, 'demand_scores': demand_scores,
            'scoring_weights': weights,
            'user_skills_ranked': ranked_skills, 'roadmap_with_courses': roadmap,
            'full_roadmap': full, 'roadmaps_by_profession': summaries, 'context': context,
            '_formData': profile,
        }

    @staticmethod
    def _live_roadmaps(courses, profiles: dict, known: set[str], lang: str) -> dict[str, dict]:
        """Each offered profession's roadmap, with courses for the skills the user lacks (looked up once per skill)."""
        found: dict[str, list] = {}
        summaries = {}
        for name, item in profiles.items():
            plan = market_profiles.roadmap(item, known)
            with_courses = {}
            for category, missing in plan['gap'].items():
                with_courses[category] = {}
                for skill in missing:
                    if skill not in found:
                        found[skill] = courses.find_courses(skill, lang)
                    with_courses[category][skill] = {'courses': found[skill]}
            summaries[name] = {**plan, 'roadmap_with_courses': with_courses}
        return summaries
