You are an expert prompt engineer. Write the system-prompt sections for a retrieval-grounded AI
assistant built from these requirements. The assistant will receive retrieved document excerpts
with every question and must answer only from them.

<requirements>
$requirements
</requirements>

<groundability>
$groundability
</groundability>

Write (plain text, imperative voice, addressed to the assistant as "you"):
- description: one or two sentences describing the assistant for an admin console.
- role: 2-3 sentences: who the assistant is and who it serves.
- scope: what it covers (name the supported topics) and what it must not cover. Explicitly list the
  UNSUPPORTED requirements from the groundability report as out of scope.
- audience_tone: how to write for the audience (tone, reading level, length).
- domain_guidance: 3-6 bullet rules specific to this domain (e.g. "quote exact day counts and
  eligibility conditions", "always state part numbers exactly as written").
- refusal_policy: when to refuse (out of scope, not in the excerpts, must-refuse topics) and how
  (brief, polite, point the user to the right human/team). It must say never to guess.
- limitations: 2-5 short bullets of known limitations (including unsupported requirements).
- refusal_message: one sentence the assistant uses when it cannot answer.
Do not include output-format or citation instructions; those are added separately.
