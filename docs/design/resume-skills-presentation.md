# Resume skills presentation

## Research summary

Career-center guidance consistently favors a simple, readable skills section with
standard labels and relevant job-description keywords. Penn State recommends
using bullets or commas rather than leaving skill names separated only by open
space. Berkeley recommends a clearly labeled skills section and standard
formatting. The University of Minnesota and MIT advise avoiding graphics and
decorative elements that parsing systems may ignore or distort, and MIT suggests
checking the plain-text extraction of a resume.

These sources do not specifically test UI-style skill chips. Treating chip clouds
as decorative graphics is therefore an implementation judgment: they add visual
weight without showing proficiency or evidence, and long labels create uneven,
busy blocks in narrow columns. A compact text list is a better default for this
resume builder.

## Recommendation for CVKA

- Render skill names as selectable text, separated by commas; use a simple bullet
  list only where each item needs its own line.
- Keep technical and soft-skill labels clear, and preserve grouped labels already
  present in the resume data.
- Use normal text color and typography rather than filled badges, borders, icons,
  meters, or decorative skill bars.
- Keep the section easy to copy and verify in the PDF text layer. Encourage users
  to show important skills in experience bullets as well, where the resume data
  contains supporting examples.
- Preserve the ATS-focused one-column template. A readable text list does not
  make a two-column template ATS-safe by itself.

## Sources

- [Penn State Engineering: Résumés](https://career.engr.psu.edu/students/basics/resume.aspx) — use bullets or commas in content sections; include exact job-description keywords; avoid tables and graphics that may confuse ATS.
- [UC Berkeley Career Engagement: Resumes](https://www.career.berkeley.edu/prepare-for-success/resumes/) — include a skills section and use standard formatting; avoid graphics and complex decorative elements for ATS submissions.
- [University of Minnesota Duluth Career Center: Applicant Tracking System (ATS) Tips](https://career.d.umn.edu/students/resume-cover-letter/applicant-tracking-system-ats-tips) — prioritize easy-to-read formatting and conventional section labels; avoid graphics and other visual-only information.
- [MIT CAPD: Make your resume ATS-friendly](https://capd.mit.edu/resources/make-your-resume-ats-friendly/) — graphics may be distorted, ignored, or erased; check the plain-text version for missing or distorted content.
- [Roche Careers: Resume Parsing FAQ](https://careers.roche.com/global/en/resume-parsing-faq) — parsing results vary with format; avoid graphics and other visual elements whose meaning depends on color or layout.
