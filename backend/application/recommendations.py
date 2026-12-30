"""Recommendation orchestration, with plain data in and plain data out."""
from collections.abc import Iterable
from datetime import timedelta
from time import monotonic, perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from application import market_profiles
from application.learning_path import learning_path
from application.runtime import Runtime
from application.course_lookup import fill_from_other_languages, not_paid
from application.vacancy_matches import canonical_skills, known_skills, match_vacancies, similar_skill, unrecognized_skills
from domain.ranking import (
    DEMAND_MARKET_SHARE_COEF, DEMAND_TREND_COEF, LIVE_MARKET_COEF, LIVE_SKILL_COEF, SKILL_MATCHER_COEF,
    get_top_profession,
)
from infrastructure import content_store, database, market_store


def rank_live_profiles(
    profiles: dict[str, market_profiles.ProfessionProfile],
    known: set[str],
) -> tuple[str, dict[str, float], list[str], dict[str, float], dict[str, dict[str, Any]]]:
    """Rank live vacancy profiles for `known` canonical skills using the single live scoring formula."""
    skill_scores = {name: market_profiles.fit(item, known) for name, item in profiles.items()}
    demand_scores = market_profiles.demand(profiles)
    top, final_scores, top_2 = get_top_profession(
        skill_scores, demand_scores, LIVE_SKILL_COEF, 0, LIVE_MARKET_COEF,
    )
    return top, final_scores, top_2, skill_scores, demand_scores


def extract_done_skill_names(done_skills: Iterable[str]) -> list[str]:
    """Strip optional `category::` prefixes from roadmap progress keys."""
    names: list[str] = []
    seen: set[str] = set()
    for raw in done_skills:
        if not isinstance(raw, str):
            continue
        name = raw.split('::', 1)[1] if '::' in raw else raw
        cleaned = name.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            names.append(cleaned)
    return names


class RecommendationService:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime

    def _open_postings(self, profession: str, country: str) -> list[Any]:
        if self.runtime.open_postings is not None:
            return self.runtime.open_postings(profession, country)
        return market_store.list_recent_vacancies(
            profession, country, database.now() - timedelta(days=market_profiles.WINDOW_DAYS))

    def recommend(self, profile: dict[str, Any]) -> dict[str, Any]:
        result, _ = self.recommend_timed(profile)
        return result

    def recommend_timed(self, profile: dict[str, Any]) -> tuple[dict[str, Any], dict[str, float]]:
        t_warmup = perf_counter()
        llm = self.runtime.get('llm')
        country = profile.get('country') or market_profiles.COUNTRY
        market = self.runtime.profiles(country)
        warmup_ms = (perf_counter() - t_warmup) * 1000.0

        skills = profile['skills']
        lang = profile['lang']

        t_market = perf_counter()
        profiles = market.get()
        market_ms = (perf_counter() - t_market) * 1000.0

        if profiles and len(profiles) >= 2:
            t_ranking = perf_counter()
            known = known_skills(skills)
            top, final_scores, top_2, skill_scores, demand_scores = rank_live_profiles(profiles, known)
            weights = {'skill_matcher': LIVE_SKILL_COEF, 'demand_market_share': LIVE_MARKET_COEF}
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
                                   demand_scores=demand_scores, roadmap_with_courses=roadmap, country=country)
        ranking_ms += (perf_counter() - t_context) * 1000.0

        unknown = unrecognized_skills(skills)
        result = {
            'top_profession': top, 'session_id': str(uuid4()), 'alternative_profession': top_2[1],
            'final_scores': final_scores, 'skill_scores': skill_scores, 'demand_scores': demand_scores,
            'scoring_weights': weights,
            'roadmap_with_courses': roadmap,
            'full_roadmap': full, 'roadmaps_by_profession': summaries, 'context': context,
            'unrecognized_skills': unknown,
            'skill_suggestions': {raw: found for raw in unknown if (found := similar_skill(raw))}, '_formData': profile,
        }
        timings = {
            'warmup': warmup_ms,
            'market': market_ms,
            'ranking': ranking_ms,
            'courses': courses_ms,
        }
        return result, timings

    def learning_path(self, profession: str, skills: list[str], *, lang: str = 'en',
                      country: str = market_profiles.COUNTRY) -> dict[str, Any]:
        """The profession's missing skills as one ordered path (application.learning_path)."""
        empty = {'profession': profession, 'total': 0, 'ready_before': 0, 'steps': []}
        profiles = self.runtime.profiles(country).get()
        if not profiles or profession not in profiles:
            return empty
        gap = market_profiles.roadmap(profiles[profession], known_skills(skills))['gap']
        steps = [(category, skill) for category, group in gap.items() for skill in group]
        try:
            rows = self._open_postings(profession, country)
        except (SQLAlchemyError, RuntimeError):
            rows = []
        names = [skill for _, skill in steps]
        courses = fill_from_other_languages(names, not_paid(content_store.get_skill_courses(names, lang) or {}), lang)

        def main_course(skill: str) -> dict | None:
            # The one the page shows first: free courses go before those of an unknown price (utils/courses.js).
            found = courses.get(skill) or []
            return next((course for course in found if course.get('price_type') == 'free'), next(iter(found), None))

        return {'profession': profession, **learning_path(rows, skills, steps, main_course)}

    def evaluate_progress(
        self,
        profession: str,
        skills: list[str],
        done_skills: list[str],
        country: str = market_profiles.COUNTRY,
    ) -> dict[str, Any]:
        """Recalculate coverage, vacancy readiness, and profession rank with marked roadmap skills added."""
        done_names = extract_done_skill_names(done_skills)
        base_known = known_skills(skills)
        done_known = known_skills(done_names)
        combined_known = base_known | done_known
        combined_skills = [*skills, *done_names]
        marked_count = len(canonical_skills(done_names) - base_known) or len(
            {name.lower() for name in done_names} - {s.strip().lower() for s in skills}
        )

        profiles = self.runtime.profiles(country).get()
        if profiles and len(profiles) >= 2 and profession in profiles:
            _, scores_before, _, _, _ = rank_live_profiles(profiles, base_known)
            _, scores_after, _, _, _ = rank_live_profiles(profiles, combined_known)
            ranks_before = {name: index + 1 for index, name in enumerate(scores_before)}
            ranks_after = {name: index + 1 for index, name in enumerate(scores_after)}

            prof = profiles[profession]
            plan_before = market_profiles.roadmap(prof, base_known)
            plan_after = market_profiles.roadmap(prof, combined_known)
            total_key = sum(len(group) for group in plan_before['full'].values())
            key_before = total_key - sum(len(group) for group in plan_before['gap'].values())
            key_after = total_key - sum(len(group) for group in plan_after['gap'].values())

            total_weight = sum(prof.shares.values())
            cov_before = round(sum(share for s, share in prof.shares.items() if s in base_known) / total_weight, 3) if total_weight else None
            cov_after = round(sum(share for s, share in prof.shares.items() if s in combined_known) / total_weight, 3) if total_weight else None
            ready_before: int | None = None
            ready_after: int | None = None
            try:
                rows = self._open_postings(profession, country)
                if rows:
                    matched_before = match_vacancies(rows, skills, country)
                    matched_after = match_vacancies(rows, combined_skills, country)
                    ready_before = len(matched_before['ready'])
                    ready_after = len(matched_after['ready'])
                    if matched_before['market']['coverage'] is not None:
                        cov_before = matched_before['market']['coverage']
                        cov_after = matched_after['market']['coverage']
            except (SQLAlchemyError, RuntimeError):
                pass

            return {
                'profession': profession,
                'marked_count': marked_count,
                'key_skills_before': key_before,
                'key_skills_after': key_after,
                'key_skills_total': total_key,
                'demand_coverage_before': cov_before,
                'demand_coverage_after': cov_after,
                'ready_vacancies_before': ready_before,
                'ready_vacancies_after': ready_after,
                'rank_before': ranks_before.get(profession),
                'rank_after': ranks_after.get(profession),
                'total_professions': len(scores_after),
                'score_before': scores_before.get(profession),
                'score_after': scores_after.get(profession),
            }

        # Fallback path when live market profiles are unavailable (built-in 2023 profiles).
        matcher = self.runtime.get('skill_matcher')
        demand = self.runtime.get('demand')
        courses = self.runtime.get('course_finder')
        demand_scores = demand.get_scores()
        _, scores_before, _ = get_top_profession(matcher.get_scores(skills), demand_scores)
        _, scores_after, _ = get_top_profession(matcher.get_scores(combined_skills), demand_scores)
        ranks_before = {name: index + 1 for index, name in enumerate(scores_before)}
        ranks_after = {name: index + 1 for index, name in enumerate(scores_after)}

        gap_before, full = courses.get_roadmap_with_courses(profession=profession, student_skills=skills, lang='en')
        gap_after, _ = courses.get_roadmap_with_courses(profession=profession, student_skills=combined_skills, lang='en')
        total_key = sum(len(group) for group in full.values())
        key_before = total_key - sum(len(group) for group in gap_before.values())
        key_after = total_key - sum(len(group) for group in gap_after.values())
        cov_before = round(key_before / total_key, 3) if total_key else None
        cov_after = round(key_after / total_key, 3) if total_key else None

        return {
            'profession': profession,
            'marked_count': marked_count,
            'key_skills_before': key_before,
            'key_skills_after': key_after,
            'key_skills_total': total_key,
            'demand_coverage_before': cov_before,
            'demand_coverage_after': cov_after,
            'ready_vacancies_before': None,
            'ready_vacancies_after': None,
            'rank_before': ranks_before.get(profession),
            'rank_after': ranks_after.get(profession),
            'total_professions': len(scores_after),
            'score_before': scores_before.get(profession),
            'score_after': scores_after.get(profession),
        }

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
        stored = content_store.get_skill_courses(missing_skills, lang) if now_mono >= retry_at else None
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
                    content_store.upsert_skill_courses([(skill, lang, computed[skill]) for skill in unmatched], keep_existing=True)
            else:
                self.runtime.fill_courses_in_background(unmatched, lang, store=stored is not None)

        # A plan offers free courses only; paid ones from the old catalog stay until the weekly refresh replaces them.
        found = not_paid(found)
        if stored is not None:
            found = fill_from_other_languages(missing_skills, found, lang)
        summaries = {}
        for name, plan in plans.items():
            with_courses = {
                category: {skill: {'courses': found.get(skill, [])} for skill in missing}
                for category, missing in plan['gap'].items()
            }
            summaries[name] = {**plan, 'roadmap_with_courses': with_courses}
        return summaries
