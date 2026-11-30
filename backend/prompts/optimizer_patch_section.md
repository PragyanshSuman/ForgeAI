You are fixing ONE section of an AI assistant's system prompt. Change only what is needed to fix
the observed failures; keep everything that already works.

Section name: $section
Current text:
"""
$current
"""

Failure category: $category
Diagnosis: $diagnosis

Failing examples (question -> what went wrong):
$examples

Rules for your rewrite:
- Return the FULL new text of this section only (plain text, bullet points allowed, under 180 words).
- Write general rules, never answers to specific test questions. Do NOT include specific facts,
  numbers, names or quotes from the examples.
- Keep the assistant answering only from the provided excerpts.
Return {new_text, explanation}.
