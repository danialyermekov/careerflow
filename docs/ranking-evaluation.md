# Profession ranking evaluation

## Findings (written by hand; the tables below are generated)

- The production ranking (skill fit 0.85 + √share 0.15) places the true profession first in 46.8% of cases and in the top three in 70.3%, averaged over 20 professions; on the vacancies of Russia 46.8% and 72.5%. With about 2,900 cases one percentage point is about the sampling error, so differences below ~2 points mean nothing.
- On 25 December 2026 the less usual skills of a profession (5% of its vacancies and more) began to count with their own share, and a profession whose vacancies name many skills stopped being divided by all of them. On the same vacancies top-1 rose from 44.4% to 46.8% and top-3 from 67.5% to 70.3%; among the seven original professions top-1 rose from 53.5% to 56.3%. Before, PHP, C#, Unity or Spring alone fitted no profession at all.
- The report of 15 December gave 50.7%, on 3,751 vacancies. The two cannot be compared: there are three times more vacancies now, and other rules read their skills.
- The 60/20/20 proposal scores 23.4%: its linear size term makes Software Engineer win 60.7% of weak profiles. Without the size term it reaches 38.4%, the same as plain coverage.
- Plain coverage loses about 8 points to skill fit, which also uses how many of the user's skills a profession needs.
- The "ready for a vacancy" term adds nothing measurable on top of skill fit (46.5% vs 46.8%), so it stays out of the ranking. It stays in the vacancy block, where it is easy to explain.
- Any demand weight up to 0.3 changes top-1 by less than a point. The current 0.15 is cheap.
- Among the seven original professions, the current ranking reaches 56.3% top-1 against 25.0% for the 2023 TF-IDF model. The comparison favours the current ranking: its profiles come from the same vacancies (leave-one-out), while TF-IDF was built from 2023 postings with partly different skill names.
- Weakest professions: IT Support (6.0%), Software Engineer (11.3%) and Solutions Architect (22.0%). They are broad titles that share skills with System Administrator, Backend and Cloud; the confusions below are mostly between neighbouring roles.
- Limits: vacancy skills stand in for candidate profiles, and the labels come from title rules. Real user profiles with a chosen profession would be a better test once there are enough of them.
- The daily collector reruns this evaluation on the database; each run's report is in the job summary and the `ranking-evaluation` artifact.

Data: a snapshot of the collected vacancies of Kazakhstan, 12452 vacancies in 20 professions with at least 25 vacancies. Generated 2026-12-25 by `backend/scripts/evaluate_ranking.py`.

## Method

- Up to 150 vacancies per profession with at least 3 recognised required skills (2881 cases). Each keeps a random 50% of its skills (at least one): a partial profile, like a beginner who knows part of the stack.
- Profiles are rebuilt without the vacancy under test (leave-one-out).
- Metrics are averaged per profession (macro), so the largest profession does not dominate: top-1, top-3 and MRR (mean of 1 / rank of the true profession).
- "Weak profiles": cases left with one or two skills; the line shows how often the most common winner wins them.
- The label says whose skills these are. Demand is a product choice, so any demand weight lowers these numbers; the sweep below prices it.

## All professions

| Approach | Top-1 | Top-3 | MRR | Most common winner on weak profiles |
|---|---|---|---|---|
| Current: skill fit 0.85 + √share 0.15 | 46.8% | 70.3% | 0.615 | System Administrator, 9.9% of 1288 |
| Proposal: coverage 0.6 + ready 0.2 + size 0.2 | 23.4% | 58.3% | 0.446 | Software Engineer, 60.7% of 1288 |
| Proposal without size: coverage 0.75 + ready 0.25 | 38.4% | 65.1% | 0.553 | Data Analyst, 12.7% of 1288 |
| Skill fit 0.75 + ready 0.25 | 46.5% | 70.5% | 0.615 | 1C Developer, 10.6% of 1288 |
| Coverage only | 38.4% | 62.0% | 0.535 | Data Analyst, 12.5% of 1288 |

## Demand weight sweep (current skill fit, √share)

| Demand weight | Top-1 | Top-3 | MRR |
|---|---|---|---|
| 0.00 | 47.0% | 70.3% | 0.614 |
| 0.05 | 46.6% | 70.4% | 0.614 |
| 0.10 | 46.8% | 70.3% | 0.615 |
| 0.15 | 46.8% | 70.3% | 0.615 |
| 0.20 | 46.7% | 70.2% | 0.614 |
| 0.30 | 46.0% | 70.1% | 0.610 |

## Partial-profile size (current ranking)

| Skills kept | Top-1 | Top-3 | MRR |
|---|---|---|---|
| 30% | 41.1% | 65.0% | 0.565 |
| 50% | 46.8% | 70.3% | 0.615 |
| 80% | 52.2% | 75.5% | 0.663 |

## The seven original professions only

Ranking among these seven, so the 2023 TF-IDF model can take part.

| Approach | Top-1 | Top-3 | MRR |
|---|---|---|---|
| Current | 56.3% | 86.8% | 0.727 |
| Proposal | 21.8% | 78.5% | 0.512 |
| Coverage only | 47.0% | 75.8% | 0.642 |
| 2023 TF-IDF + 2023 demand | 25.0% | 50.5% | 0.455 |

## Current ranking by profession

| Profession | Cases | Top-1 | Top-3 | MRR |
|---|---|---|---|---|
| UI/UX Designer | 83 | 79.5% | 89.2% | 0.856 |
| Mobile Developer | 136 | 77.9% | 87.5% | 0.836 |
| 1C Developer | 112 | 74.1% | 83.0% | 0.803 |
| Frontend Developer | 150 | 70.7% | 85.3% | 0.791 |
| Data Engineer | 150 | 60.7% | 85.3% | 0.747 |
| Cloud Engineer | 150 | 59.3% | 81.3% | 0.729 |
| System Administrator | 150 | 54.7% | 70.0% | 0.660 |
| Machine Learning Engineer | 150 | 54.0% | 81.3% | 0.704 |
| Data Analyst | 150 | 51.3% | 85.3% | 0.679 |
| Backend Developer | 150 | 50.7% | 78.0% | 0.670 |
| Business Analyst | 150 | 48.0% | 72.7% | 0.629 |
| Project Manager | 150 | 46.0% | 66.0% | 0.584 |
| Product Manager | 150 | 40.0% | 61.3% | 0.533 |
| Security Engineer | 150 | 34.7% | 57.3% | 0.502 |
| Data Scientist | 150 | 34.0% | 86.7% | 0.603 |
| QA Engineer | 150 | 32.7% | 62.0% | 0.514 |
| Full-stack Developer | 150 | 28.7% | 64.0% | 0.505 |
| Solutions Architect | 150 | 22.0% | 46.0% | 0.398 |
| Software Engineer | 150 | 11.3% | 24.0% | 0.271 |
| IT Support Specialist | 150 | 6.0% | 38.7% | 0.283 |

Most frequent confusions (true → ranked first):

- IT Support Specialist → System Administrator: 53
- Data Scientist → Machine Learning Engineer: 43
- Data Scientist → Data Analyst: 30
- Full-stack Developer → Frontend Developer: 26
- System Administrator → Cloud Engineer: 26
- Cloud Engineer → Backend Developer: 25
- Data Analyst → Data Engineer: 24
- Data Engineer → Data Analyst: 24

Ready means at most 1 missing required skill (the vacancy block uses the same rule; "almost" allows 3).
