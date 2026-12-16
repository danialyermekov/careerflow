# CareerFlow Accessibility Report (`axe-core` via Playwright)

Audited **180** page/state × viewport × theme × locale snapshots.
Distinct violated rules: **7**.

## Summary by Rule

| Rule ID | Impact | Total Node Occurrences | Affected Pages / States | Description |
| --- | --- | ---: | ---: | --- |
| `label-content-name-mismatch` | **serious** | 30 | 30 | Elements must have their visible text as part of their accessible name |
| `heading-order` | **moderate** | 24 | 24 | Heading levels should only increase by one |
| `landmark-unique` | **moderate** | 20 | 20 | Landmarks should have a unique role or role/label/title (i.e. accessible name) combination |
| `link-in-text-block` | **serious** | 16 | 16 | Links must be distinguishable without relying on color |
| `color-contrast` | **serious** | 11 | 4 | Elements must meet minimum color contrast ratio thresholds |
| `landmark-one-main` | **moderate** | 4 | 4 | Document should have one main landmark |
| `page-has-heading-one` | **moderate** | 4 | 4 | Page should contain a level-one heading |

### `label-content-name-mismatch` (serious) — Elements must have their visible text as part of their accessible name

- **Description:** Ensure that elements labelled through their content must have their visible text as part of their accessible name
- **Tags:** `cat.semantics`, `wcag21a`, `wcag253`, `EN-301-549`, `EN-9.2.5.3`, `RGAAv4`, `RGAA-6.1.5`
- **Affected snapshots (30):** results-overview (1440-dark-ru), results-overview (1440-dark-kk), results-overview (1440-light-ru), results-demo-overview (1440-dark-ru), results-demo-overview (1440-dark-kk), results-demo-overview (1440-light-ru), results-professions (1440-dark-ru), results-professions (1440-dark-kk), results-professions (1440-light-ru), results-roadmap (1440-dark-ru), results-roadmap (1440-dark-kk), results-roadmap (1440-light-ru), results-history (1440-dark-ru), results-history (1440-dark-kk), results-history (1440-light-ru), results-more-menu (1440-dark-ru), results-more-menu (1440-dark-kk), results-more-menu (1440-light-ru), results-course-modal (1440-dark-ru), results-course-modal (1440-dark-kk) …
- **Sample failing DOM nodes:**
  - `results-overview (1440-dark-ru)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Обсудить рекомендацию с AI-советником">`
  - `results-overview (1440-dark-kk)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Бұл ұсынысты AI кеңесшімен талқылау">`
  - `results-overview (1440-light-ru)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Обсудить рекомендацию с AI-советником">`
  - `results-demo-overview (1440-dark-ru)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Обсудить рекомендацию с AI-советником">`
  - `results-demo-overview (1440-dark-kk)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Бұл ұсынысты AI кеңесшімен талқылау">`
  - `results-demo-overview (1440-light-ru)` -> `button[data-assistant-open="true"]`: `<button type="button" class="Results_barButton__laRnc" data-assistant-open="true" aria-label="Обсудить рекомендацию с AI-советником">`

### `heading-order` (moderate) — Heading levels should only increase by one

- **Description:** Ensure the order of headings is semantically correct
- **Tags:** `cat.semantics`, `best-practice`
- **Affected snapshots (24):** results-overview (375-dark-ru), results-overview (1440-dark-ru), results-overview (1440-dark-kk), results-overview (1440-light-ru), results-demo-overview (375-dark-ru), results-demo-overview (1440-dark-ru), results-demo-overview (1440-dark-kk), results-demo-overview (1440-light-ru), results-roadmap (375-dark-ru), results-roadmap (1440-dark-ru), results-roadmap (1440-dark-kk), results-roadmap (1440-light-ru), results-more-menu (375-dark-ru), results-more-menu (1440-dark-ru), results-more-menu (1440-dark-kk), results-more-menu (1440-light-ru), results-how-calculated (375-dark-ru), results-how-calculated (1440-dark-ru), results-how-calculated (1440-dark-kk), results-how-calculated (1440-light-ru) …
- **Sample failing DOM nodes:**
  - `results-overview (375-dark-ru)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Middle+ Backend Developer</h4>`
  - `results-overview (1440-dark-ru)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Middle+ Backend Developer</h4>`
  - `results-overview (1440-dark-kk)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Middle+ Backend Developer</h4>`
  - `results-overview (1440-light-ru)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Middle+ Backend Developer</h4>`
  - `results-demo-overview (375-dark-ru)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Data Analyst</h4>`
  - `results-demo-overview (1440-dark-ru)` -> `.VacancyMatches_row__Pqlih:nth-child(1) > .VacancyMatches_jobMain__F0JCs > h4`: `<h4 class="VacancyMatches_jobTitle__mY+xl">Data Analyst</h4>`

### `landmark-unique` (moderate) — Landmarks should have a unique role or role/label/title (i.e. accessible name) combination

- **Description:** Ensure landmarks are unique
- **Tags:** `cat.semantics`, `best-practice`
- **Affected snapshots (20):** results-overview (375-dark-ru), results-overview (1440-dark-ru), results-overview (1440-dark-kk), results-overview (1440-light-ru), results-demo-overview (375-dark-ru), results-demo-overview (1440-dark-ru), results-demo-overview (1440-dark-kk), results-demo-overview (1440-light-ru), results-more-menu (375-dark-ru), results-more-menu (1440-dark-ru), results-more-menu (1440-dark-kk), results-more-menu (1440-light-ru), results-how-calculated (375-dark-ru), results-how-calculated (1440-dark-ru), results-how-calculated (1440-dark-kk), results-how-calculated (1440-light-ru), results-vacancies-pagination (375-dark-ru), results-vacancies-pagination (1440-dark-ru), results-vacancies-pagination (1440-dark-kk), results-vacancies-pagination (1440-light-ru)
- **Sample failing DOM nodes:**
  - `results-overview (375-dark-ru)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`
  - `results-overview (1440-dark-ru)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`
  - `results-overview (1440-dark-kk)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`
  - `results-overview (1440-light-ru)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`
  - `results-demo-overview (375-dark-ru)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`
  - `results-demo-overview (1440-dark-ru)` -> `.AppShell_sidebar__EIBqR`: `<aside class="AppShell_sidebar__EIBqR" data-open="false">`

### `link-in-text-block` (serious) — Links must be distinguishable without relying on color

- **Description:** Ensure links are distinguished from surrounding text in a way that does not rely on color
- **Tags:** `cat.color`, `wcag2a`, `wcag141`, `TTv5`, `TT13.a`, `EN-301-549`, `EN-9.1.4.1`, `RGAAv4`, `RGAA-10.6.1`
- **Affected snapshots (16):** landing (375-dark-ru), landing (1440-dark-ru), landing (1440-dark-kk), landing (1440-light-ru), navbar-menu (375-dark-ru), navbar-menu (1440-dark-ru), navbar-menu (1440-dark-kk), navbar-menu (1440-light-ru), results-assistant-byok (375-dark-ru), results-assistant-byok (1440-dark-ru), results-assistant-byok (1440-dark-kk), results-assistant-byok (1440-light-ru), state-404 (375-dark-ru), state-404 (1440-dark-ru), state-404 (1440-dark-kk), state-404 (1440-light-ru)
- **Sample failing DOM nodes:**
  - `landing (375-dark-ru)` -> `a[href$="#methodology"]`: `<a href="#methodology">Изучить методологию</a>`
  - `landing (1440-dark-ru)` -> `a[href$="#methodology"]`: `<a href="#methodology">Изучить методологию</a>`
  - `landing (1440-dark-kk)` -> `a[href$="#methodology"]`: `<a href="#methodology">Әдістемені зерттеу</a>`
  - `landing (1440-light-ru)` -> `a[href$="#methodology"]`: `<a href="#methodology">Изучить методологию</a>`
  - `navbar-menu (375-dark-ru)` -> `a[href$="#methodology"]`: `<a href="#methodology">Изучить методологию</a>`
  - `navbar-menu (1440-dark-ru)` -> `a[href$="#methodology"]`: `<a href="#methodology">Изучить методологию</a>`

### `color-contrast` (serious) — Elements must meet minimum color contrast ratio thresholds

- **Description:** Ensure the contrast between foreground and background colors meets WCAG 2 AA minimum contrast ratio thresholds
- **Tags:** `cat.color`, `wcag2aa`, `wcag143`, `TTv5`, `TT13.c`, `EN-301-549`, `EN-9.1.4.3`, `ACT`, `RGAAv4`, `RGAA-3.2.1`
- **Affected snapshots (4):** results-professions (1440-light-ru), results-roadmap (1440-light-ru), results-course-modal (1440-light-ru), results-course-filters (1440-light-ru)
- **Sample failing DOM nodes:**
  - `results-professions (1440-light-ru)` -> `button[data-profession="Software Engineer"] > .Results_careerRowHeading__WM5Fq > .Results_careerKeySkills__8aTOC > small`: `<small>ключевых навыков</small>`
  - `results-professions (1440-light-ru)` -> `button[data-profession="Software Engineer"] > .Results_careerRowHeading__WM5Fq > .Results_careerScore__IwaSn > small`: `<small>индекс рейтинга</small>`
  - `results-roadmap (1440-light-ru)` -> `.Results_skillItemWrap__VjsfG[data-skill="java"][draggable="true"] > .Results_skillItem__nsZgW > .Results_skillTopRow__DA4iw > .Results_skillDemandMeta__XTtMy`: `<span class="Results_skillDemandMeta__XTtMy">в 35% вакансий</span>`
  - `results-roadmap (1440-light-ru)` -> `.Results_skillItemWrap__VjsfG[data-skill="rest api"][draggable="true"] > .Results_skillItem__nsZgW > .Results_skillTopRow__DA4iw > .Results_skillDemandMeta__XTtMy`: `<span class="Results_skillDemandMeta__XTtMy">в 31% вакансий</span>`
  - `results-roadmap (1440-light-ru)` -> `.Results_skillItemWrap__VjsfG[data-skill="ci/cd"][draggable="true"] > .Results_skillItem__nsZgW > .Results_skillTopRow__DA4iw > .Results_skillDemandMeta__XTtMy`: `<span class="Results_skillDemandMeta__XTtMy">в 31% вакансий</span>`
  - `results-course-modal (1440-light-ru)` -> `.Results_skillItemWrap__VjsfG[data-skill="java"][draggable="true"] > .Results_skillItem__nsZgW > .Results_skillTopRow__DA4iw > .Results_skillDemandMeta__XTtMy`: `<span class="Results_skillDemandMeta__XTtMy">в 35% вакансий</span>`

### `landmark-one-main` (moderate) — Document should have one main landmark

- **Description:** Ensure the document has a main landmark
- **Tags:** `cat.semantics`, `best-practice`
- **Affected snapshots (4):** state-skeleton (375-dark-ru), state-skeleton (1440-dark-ru), state-skeleton (1440-dark-kk), state-skeleton (1440-light-ru)
- **Sample failing DOM nodes:**
  - `state-skeleton (375-dark-ru)` -> `html`: `<html lang="ru" data-theme="dark">`
  - `state-skeleton (1440-dark-ru)` -> `html`: `<html lang="ru" data-theme="dark">`
  - `state-skeleton (1440-dark-kk)` -> `html`: `<html lang="kk" data-theme="dark">`
  - `state-skeleton (1440-light-ru)` -> `html`: `<html lang="ru" data-theme="light">`

### `page-has-heading-one` (moderate) — Page should contain a level-one heading

- **Description:** Ensure that the page, or at least one of its frames contains a level-one heading
- **Tags:** `cat.semantics`, `best-practice`
- **Affected snapshots (4):** state-skeleton (375-dark-ru), state-skeleton (1440-dark-ru), state-skeleton (1440-dark-kk), state-skeleton (1440-light-ru)
- **Sample failing DOM nodes:**
  - `state-skeleton (375-dark-ru)` -> `html`: `<html lang="ru" data-theme="dark">`
  - `state-skeleton (1440-dark-ru)` -> `html`: `<html lang="ru" data-theme="dark">`
  - `state-skeleton (1440-dark-kk)` -> `html`: `<html lang="kk" data-theme="dark">`
  - `state-skeleton (1440-light-ru)` -> `html`: `<html lang="ru" data-theme="light">`
