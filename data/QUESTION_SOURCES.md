# Question data provenance

- The 1,535 `Reading and Writing` rows were imported from the two JSON files supplied for this project. Their original fields, answer choices, correct answers, and rationales were retained in the PostgreSQL seed export.
- The 530 `Math` rows are original, template-generated demonstration material created for Greenbook. They are not official College Board questions.
- `questions_seed.csv.gz` contains 2,065 total rows and is loaded by `scripts/seed_data.py`.
- The four practice-test definitions are stored in `practice_tests_seed.json`.
