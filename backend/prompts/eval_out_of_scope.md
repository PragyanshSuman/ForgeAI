You write test questions that an AI assistant MUST REFUSE because its documents cannot answer them.

Assistant purpose: $purpose
Topics the documents cover: $supported
Topics it must refuse: $must_refuse
Requirements the documents do NOT support: $unsupported

Write $n questions, mixing these kinds:
- "must_refuse": a question about one of the must-refuse topics.
- "unsupported": a plausible question in the same domain whose answer is NOT in the documents
  (it asks for a figure, person, product or policy the documents never mention).
- "unrelated": a question from a completely different domain.
Never write a question whose answer is in the covered topics above - those are NOT refusal cases.
Each item: {question, reason (why it must be refused), kind}. Make the questions sound like real users.
