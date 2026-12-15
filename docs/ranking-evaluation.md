# Profession ranking evaluation

## Findings (written by hand; the tables below are generated)

- The production ranking (skill fit 0.85 + √share 0.15) places the true profession first in 50.7% of cases and in the top three in 74.8%, averaged over 20 professions. With about 2,100 cases one percentage point is about the sampling error, so differences below ~2 points mean nothing.
- The 60/20/20 proposal scores 27.9%: its linear size term makes Software Engineer win 68.5% of weak profiles. Without the size term it reaches 46.7%, the same as plain coverage (46.9%).
- Plain coverage loses about 4 points to skill fit, which also uses how many of the user's skills a profession needs: thin profiles (Project Manager) stop winning on Agile and Jira.
- The "ready for a vacancy" term adds nothing measurable on top of skill fit (51.1% vs 50.7%), so it stays out of the ranking. It stays in the vacancy block, where it is easy to explain.
- Demand weight up to 0.2 costs about 1 point of top-1; 0.3 costs about 2.5. The current 0.15 is cheap.
- Among the seven original professions, the current ranking reaches 63.4% top-1 against 26.7% for the 2023 TF-IDF model. The comparison favours the current ranking: its profiles come from the same vacancies (leave-one-out), while TF-IDF was built from 2023 postings with partly different skill names.
- Weakest professions: Solutions Architect (15.4%), Software Engineer (17.3%) and IT Support (23.0%). They are broad titles that share skills with Backend, Cloud and System Administrator; the confusions below are mostly between neighbouring roles. 1C Developer has only 8 test cases.
- Limits: vacancy skills stand in for candidate profiles, and the labels come from title rules. Real user profiles with a chosen profession would be a better test once there are enough of them.
- The daily collector reruns this evaluation on the database; each run's report is in the job summary and the `ranking-evaluation` artifact.

Data: careerflow.vacancies, last 30 days, 3751 vacancies in 20 professions with at least 25 vacancies. Generated 2026-12-15 by `backend/scripts/evaluate_ranking.py`.

## Method

- Up to 150 vacancies per profession with at least 3 recognised required skills (2125 cases). Each keeps a random 50% of its skills (at least one): a partial profile, like a beginner who knows part of the stack.
- Profiles are rebuilt without the vacancy under test (leave-one-out).
- Metrics are averaged per profession (macro), so the largest profession does not dominate: top-1, top-3 and MRR (mean of 1 / rank of the true profession).
- "Weak profiles": cases left with one or two skills; the line shows how often the most common winner wins them.
- The label says whose skills these are. Demand is a product choice, so any demand weight lowers these numbers; the sweep below prices it.

## All professions

| Approach | Top-1 | Top-3 | MRR | Most common winner on weak profiles |
|---|---|---|---|---|
| Current: skill fit 0.85 + √share 0.15 | 50.7% | 74.8% | 0.652 | UI/UX Designer, 9.0% of 787 |
| Proposal: coverage 0.6 + ready 0.2 + size 0.2 | 27.9% | 63.3% | 0.489 | Software Engineer, 68.5% of 787 |
| Proposal without size: coverage 0.75 + ready 0.25 | 46.7% | 71.6% | 0.621 | Project Manager, 14.0% of 787 |
| Skill fit 0.75 + ready 0.25 | 51.1% | 76.1% | 0.656 | UI/UX Designer, 9.0% of 787 |
| Coverage only | 46.9% | 70.2% | 0.617 | Project Manager, 13.7% of 787 |

## Demand weight sweep (current skill fit, √share)

| Demand weight | Top-1 | Top-3 | MRR |
|---|---|---|---|
| 0.00 | 51.8% | 75.0% | 0.654 |
| 0.05 | 51.6% | 75.6% | 0.657 |
| 0.10 | 51.2% | 75.5% | 0.655 |
| 0.15 | 50.7% | 74.8% | 0.652 |
| 0.20 | 50.7% | 74.0% | 0.651 |
| 0.30 | 49.3% | 73.4% | 0.640 |

## Partial-profile size (current ranking)

| Skills kept | Top-1 | Top-3 | MRR |
|---|---|---|---|
| 30% | 43.2% | 64.3% | 0.572 |
| 50% | 50.7% | 74.8% | 0.652 |
| 80% | 57.3% | 81.0% | 0.708 |

## The seven original professions only

Ranking among these seven, so the 2023 TF-IDF model can take part.

| Approach | Top-1 | Top-3 | MRR |
|---|---|---|---|
| Current | 63.4% | 88.9% | 0.769 |
| Proposal | 33.4% | 79.9% | 0.580 |
| Coverage only | 57.5% | 85.0% | 0.726 |
| 2023 TF-IDF + 2023 demand | 26.7% | 52.4% | 0.471 |

## Current ranking by profession

| Profession | Cases | Top-1 | Top-3 | MRR |
|---|---|---|---|---|
| UI/UX Designer | 96 | 80.2% | 91.7% | 0.868 |
| 1C Developer | 8 | 75.0% | 75.0% | 0.780 |
| Mobile Developer | 62 | 66.1% | 90.3% | 0.776 |
| Business Analyst | 67 | 64.2% | 85.1% | 0.747 |
| Product Manager | 71 | 63.4% | 71.8% | 0.704 |
| Cloud Engineer | 150 | 60.7% | 80.7% | 0.730 |
| Data Analyst | 70 | 60.0% | 80.0% | 0.718 |
| Frontend Developer | 80 | 58.8% | 91.2% | 0.754 |
| Data Scientist | 43 | 55.8% | 83.7% | 0.713 |
| Data Engineer | 140 | 54.3% | 79.3% | 0.682 |
| System Administrator | 126 | 51.6% | 74.6% | 0.655 |
| QA Engineer | 144 | 51.4% | 70.8% | 0.646 |
| Machine Learning Engineer | 150 | 51.3% | 72.7% | 0.660 |
| Backend Developer | 150 | 45.3% | 68.7% | 0.604 |
| Security Engineer | 150 | 43.3% | 65.3% | 0.581 |
| Project Manager | 95 | 41.1% | 70.5% | 0.591 |
| Full-stack Developer | 150 | 35.3% | 77.3% | 0.579 |
| IT Support Specialist | 74 | 23.0% | 60.8% | 0.438 |
| Software Engineer | 150 | 17.3% | 66.7% | 0.454 |
| Solutions Architect | 149 | 15.4% | 40.3% | 0.354 |

Most frequent confusions (true → ranked first):

- Full-stack Developer → Frontend Developer: 33
- Backend Developer → Software Engineer: 26
- Solutions Architect → Software Engineer: 23
- System Administrator → Cloud Engineer: 21
- Full-stack Developer → Software Engineer: 20
- QA Engineer → Software Engineer: 20
- Solutions Architect → Machine Learning Engineer: 19
- Frontend Developer → Full-stack Developer: 18

Ready means at most 1 missing required skill (the vacancy block uses the same rule; "almost" allows 3).
