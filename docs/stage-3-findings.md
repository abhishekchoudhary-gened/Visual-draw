# Stage 3 findings: upload, extraction and selection (2026-12-14)

On the Run tab, upload a chapter PDF with its book, subject, grade, chapter number and title, and optionally its page
range. The run reads the pages, finds the figures and gives each a role, and the flow shows its progress as it goes (for
example "reading page 7 of 12"). The Visuals tab lists every figure group with its textbook crops, its role, and the
model's reason in plain words.

## How it reuses production

`bridge/extract_figures.py` runs inside the backend's own environment and calls ingestion's code unchanged: render
pages, `read_pages` (`page_structure_v4`), `build_sections`, figure grouping, and `_propose_roles` (`figure_role_v2`),
with production's reference crop. The models are the backend's defaults: `gemini-3.1-flash-lite`, with
`gemini-3.8-flash` for pages the first model cannot read. The project is the GenEd Vertex project. Page readings are
cached in `data/backend-cache`, so running the same PDF again costs only the role calls.

**Selected** means every role but `decorative`, which is what production redraws.

Two private functions (`_group`, `_propose_roles`) are used as they are. A refactor in the backend can break the
bridge; it fails loudly, with the reason shown on the run.

## First run: Ganita Prakash Grade 6, Chapter 1 (PDF pages 1–12)

10 figure groups found and 7 selected: 4 teaching, 3 exercise. 3 were decorative: the "Math Talk" and "Try This"
icons. Role proposal took 6 calls and about 7,000 tokens.

- **Table 2 on page 4 (dot pictures of number sequences) is not found as a figure.** The page reader takes it for a
  table. The same reader runs in production, so production most likely misses it too. Worth checking against
  production's figure groups.
- Pages 13–17 are the chapter's solutions; they repeat the section numbers, which ingestion refuses. The page range
  must stop before them (the form says so).

## Known differences from production

- Production links figures to the printed questions it extracts (its question stage) and only asks the model about
  the rest. This experiment does no question extraction, so the model classifies every group. A question's figure
  may come out `exercise` here where production links it to its question.
- Partner overrides (regrouping, role changes) are not applied: this is the model's first proposal.
- Production's ingestion model may differ from the backend's default (`RAG_MODEL` on the production VM). The model
  used is recorded on every run.

## Not done yet

- The comparison with production's own selection for the chapter that is live, which needs a read-only look at its
  figure groups. It belongs to Stage 6, or comes earlier if useful.
