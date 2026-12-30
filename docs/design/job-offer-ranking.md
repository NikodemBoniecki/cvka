# Job offer search ranking and bulk queueing

## Search ranking

The Offers page lets the user choose a ready master resume. Its initial choice follows the Queue page: the previously selected queue resume, then the default master, then the first ready master. Changing the resume recalculates the current search results.

Rank offers by the proportion of distinct, meaningful words in the full offer description that also occur in the selected resume. Include words from the resume summary, work experience, projects, education, and explicitly listed skills, certifications, and languages. A literal word match is sufficient: for example, `Excel` in the resume matches `Microsoft Excel and pivot tables` in an offer. Keep short technology names such as `C` and `Go`. Do not infer skills, experience, synonyms, seniority, or qualifications. Show the matched terms and coverage so users can understand the ordering. Fetch descriptions with at most four requests in flight. When a full offer description cannot be fetched, leave that offer unscored and place it after scored offers.

Sort by descending coverage with stable source order for ties. Mark the first third of the current search results as the best matches, rounding up. The rest remain visible below them. Empty or incomplete resumes and offers must not invent matches.

## Queue actions

Keep the existing per-offer action. “Add all to queue” processes every current search result that is not already in CVKA or saved as a draft. Use the existing saved-offer endpoint so offer import, deduplication, and the later Queue page resume and question flow remain unchanged. Process sequentially, continue after individual errors, and report which offers failed while keeping successful additions. Repeated activation must not create duplicates.

## Module seam

The matching module accepts a resume and offer text and returns a deterministic coverage score and matched terms. The Offers page owns resume and search state, description loading, display grouping, and the existing saved-offer calls. Tests exercise matching through its exported function and enqueue behavior through the Offers page with API calls mocked at the network seam.
