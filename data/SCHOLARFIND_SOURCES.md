# ScholarFind data notes

ScholarFind is a demonstration of college discovery for U.S. undergraduate institutions. It is not an admissions service and does not represent any listed university.

## What is displayed

- Recent first-year admission rates and SAT reference ranges, used as broad historical context.
- Current or recently published first-year application deadlines for the 2026–27 cycle where an official school page was available.
- Official application, admissions, and financial-aid links.
- High-level international financial-aid notes, with particular attention to applicants educated outside the United States.

Every school record in `static/data/schools.json` contains its official source links and the date it was reviewed. Admission rates and score ranges can change from one entering class to another, and program-level results may differ from university-wide figures.

## Greenbook profile estimate

The displayed percentage is a transparent demo calculation, not an official or validated acceptance probability. The calculation:

1. Starts with the school’s recent admission rate.
2. Adjusts for SAT distance from a recent reference median when the school considers SAT scores.
3. Optionally adjusts for GPA distance from a school-level academic target.
4. Optionally adjusts for the average of five WAEC grades, including English and Mathematics.

Test-free schools ignore the SAT adjustment. Highly selective schools remain difficult in the model even when a student has strong inputs. Universities also evaluate course rigor, essays, recommendations, activities, context, institutional priorities, program capacity, and many other factors that the demo does not model.

## Verification

The data was last reviewed on **August 6, 2026**. Before applying, students should always open the official admissions and financial-aid pages shown in each school’s ScholarFind detail view and confirm:

- the correct entry year and deadline,
- whether an application plan is binding,
- current testing policy,
- program-specific requirements,
- international financial-aid eligibility,
- proof-of-funding and English-proficiency requirements.
