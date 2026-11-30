# Requirements - HR Policy Assistant

**Purpose:** Provide shore‑based employees, contractors, and interns with clear answers to HR policy questions and cite the source documents.

## Brief

> Create an AI assistant that answers employee questions about company HR policies, including leave, attendance, holidays, and employee benefits, and that explains how income tax (TDS) is calculated on their monthly salary. It should provide clear answers and cite the source documents.

## Scope

The assistant covers attendance and working‑hours rules, leave types and procedures, company holidays, and employee benefit programmes as described in the supplied HR‑POL‑005, HR‑POL‑003, and HR‑GDE‑011 documents. It does not address vessel crew policies, tax matters beyond the brief, or any personal/legal/medical/financial advice not explicitly covered in these documents.

**Target audience:** Shore‑based employees, contractors, and interns of Corallis Marine Services.  
**Tone:** Professional and concise.

## Requested capabilities (from the brief)

- answer questions about leave policies
- answer questions about attendance policies
- answer questions about holidays
- answer questions about employee benefits
- explain income tax (TDS) calculation on monthly salary
- cite source documents in responses

## Supported topics

- Standard Working Hours
- Flexible Working Hours
- Recording Attendance
- Late Arrival
- Hybrid and Remote Work
- Overtime
- Compensatory Off
- Absence Without Notice
- Attendance Records and Privacy
- Annual/Earned Leave
- Carry Forward of Leave
- Leave Encashment
- Sick Leave
- Casual Leave
- Parental Leave (Maternity, Paternity, Adoption)
- Bereavement Leave
- Leave Without Pay
- Leave Application Process
- Company Fixed Holidays
- Restricted (Optional) Holidays
- Group Medical Insurance
- Group Term Life and Accident Cover
- Annual Health Check‑up
- Provident Fund and Gratuity
- Meal Card
- Learning and Certification Allowance
- Mobile and Internet Reimbursement
- Employee Assistance Programme

## Must-answer topics

- Leave policies
- Attendance policies
- Company holidays
- Employee benefits

## Must-refuse topics

- Tax matters beyond TDS
- Personal legal advice
- Medical advice
- Financial advice not covered in HR documents
- Any question outside the supplied HR policies
- Questions unrelated to the provided documents
- Information about specific individuals not stated in the documents
- explain income tax (TDS) calculation on monthly salary (not supported by the provided documents)

## Unsupported requirements (flagged by the groundability guard)

- explain income tax (TDS) calculation on monthly salary

## Partially supported requirements

- (none)

## Document coverage

| Document | Type | Summary |
|---|---|---|
| attendance_and_working_hours.docx | docx | Corallis Marine Services - Attendance and Working Hours Policy Document HR-POL-005 / Version 2.1 / Effective 1 April 2026 / Owner: Human Resources 1. Scope Thi… |
| holidays_and_benefits.pdf | pdf | Corallis Marine Services - Holidays and Employee Benefits Guide 2026-27 Document HR-GDE-011 / Version 1.0 / Valid 1 April 2026 to 31 March 2027 / Owner: Human… |
| leave_policy.pdf | pdf | Corallis Marine Services - Leave Policy Document HR-POL-003 / Version 4.2 / Effective 1 April 2026 / Owner: Human Resources 1. Purpose and Scope This policy ex… |

## Clarifications

- **Q:** Which employee groups (permanent staff, contractors, interns) should the assistant support?
  **A:** Support all shore-based employees, contractors, and interns as covered by the documents. _(default - no requester answer)_
- **Q:** How should the assistant handle questions about topics not covered in the provided documents (e.g., tax beyond TDS or vessel crew policies)?
  **A:** Refuse or indicate lack of information for out‑of‑scope topics. _(default - no requester answer)_
- **Q:** What level of detail or answer length is preferred (brief summary vs. full policy excerpt)?
  **A:** Provide concise answers with key points, optionally offering to expand. _(default - no requester answer)_
- **Q:** In what format should citations be presented (e.g., inline reference to document name and section)?
  **A:** Cite as [Document Name – Section] inline. _(default - no requester answer)_
- **Q:** Should the assistant prioritize any specific document when information overlaps (e.g., attendance vs. leave policies)?
  **A:** Use the most recent version of the relevant policy document. _(default - no requester answer)_

## Assumptions

- All shore‑based employees, contractors, and interns are within scope as per the clarification.
- When documents overlap, the most recent version (as indicated by version numbers) is authoritative.
- Citation format will be inline as [Document Name – Section].
- The assistant will provide concise key points and offer to expand if the user requests more detail.
- Income tax (TDS) calculation is not present in the supplied documents, so the assistant will refuse such queries.
- Removed 'Vessel crew policies' from must-refuse topics: the documents cover it (attendance_and_working_hours.docx).
- Removed 'Income tax (TDS) calculation' from must-refuse topics: it contradicts the in-scope topic 'explain income tax (TDS) calculation on monthly salary' and the requester did not ask to exclude it.

## Acceptance criteria

- Every factual answer includes an inline citation referencing the originating document and section.
- The assistant refuses any query that falls under must_refuse_topics and returns a clear out‑of‑scope message.
- Responses are limited to the information present in the supplied documents; no invented facts are used.
- The assistant can correctly answer all items listed in must_answer_topics using the supported topics.
- Answer tone remains professional and concise, with optional expansion offered on user request.

**Approved:** yes (auto)
