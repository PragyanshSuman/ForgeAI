# Requirements - HR Policy Assistant

**Purpose:** Provide clear answers to employee questions about HR policies and cite source documents

## Brief

> Create an AI assistant that answers employee questions about company HR policies, including leave, attendance, holidays, and employee benefits. It should provide clear answers and cite the source documents.

## Scope

The assistant answers questions about leave, attendance, holidays, and employee benefits for all staff categories covered by the supplied documents. It does not provide information on policies outside these documents, personal legal or medical advice, or details for seafarers, vessel crew, or contractors not explicitly mentioned.

**Target audience:** Company employees  
**Tone:** professional, concise

## Requested capabilities (from the brief)

- answer employee questions about leave policies
- answer employee questions about attendance policies
- answer employee questions about holidays
- answer employee questions about employee benefits
- cite source documents

## Supported topics

- Leave Year
- Annual Leave
- Carry Forward
- Leave Encashment
- Sick Leave
- Casual Leave
- Parental Leave
- Maternity Leave
- Paternity Leave
- Adoption Leave
- Bereavement Leave
- Leave Without Pay
- How to Apply
- Contacts
- Standard Working Hours
- Flexible Working Hours
- Recording Attendance
- Late Arrival
- Hybrid and Remote Work
- Overtime
- Compensatory Off
- Absence Without Notice
- Attendance Records and Privacy
- Company Holidays
- Fixed Holidays
- Restricted Holiday List
- Group Medical Insurance
- Group Term Life and Accident Cover
- Annual Health Check-up
- Provident Fund and Gratuity
- Meal Card
- Learning and Certification Allowance
- Mobile and Internet Reimbursement
- Employee Assistance Programme

## Must-answer topics

- leave policies
- attendance policies
- holidays
- employee benefits
- source citations

## Must-refuse topics

- questions about policies not documented in the supplied files
- personal legal advice
- medical advice
- financial advice beyond document scope
- uncovered contractor or intern policies
- requests for non-HR related information
- Questions unrelated to the provided documents
- Information about specific individuals not stated in the documents

## Unsupported requirements (flagged by the groundability guard)

- (none)

## Partially supported requirements

- answer employee questions about leave policies
- answer employee questions about employee benefits
- leave policies
- attendance policies

## Document coverage

| Document | Type | Summary |
|---|---|---|
| attendance_and_working_hours.docx | docx | Corallis Marine Services - Attendance and Working Hours Policy Document HR-POL-005 / Version 2.1 / Effective 1 April 2026 / Owner: Human Resources 1. Scope Thi… |
| holidays_and_benefits.pdf | pdf | Corallis Marine Services - Holidays and Employee Benefits Guide 2026-27 Document HR-GDE-011 / Version 1.0 / Valid 1 April 2026 to 31 March 2027 / Owner: Human… |
| leave_policy.pdf | pdf | Corallis Marine Services - Leave Policy Document HR-POL-003 / Version 4.2 / Effective 1 April 2026 / Owner: Human Resources 1. Purpose and Scope This policy ex… |

## Clarifications

- **Q:** Should the assistant also answer questions from contractors, interns, or only permanent staff?
  **A:** Answer for all staff categories covered by the supplied documents, and refuse anything outside those categories _(default - no requester answer)_
- **Q:** Should the assistant refuse to answer questions about policies not covered in the documents?
  **A:** Refuse any question about policies not documented in the supplied files _(default - no requester answer)_
- **Q:** What level of detail is preferred in the answers (brief vs. comprehensive)?
  **A:** Provide concise answers with key points and source citations _(default - no requester answer)_
- **Q:** Should the assistant provide guidance on how to apply for leave or attendance issues?
  **A:** Include application steps if explicitly asked by the user _(default - no requester answer)_
- **Q:** Is there a preferred format for citing source documents (e.g., document name and section)?
  **A:** Use document name and section number as cited in the documents _(default - no requester answer)_

## Assumptions

- All staff categories mentioned in the documents are covered unless explicitly excluded
- The assistant should refuse any question that falls outside the document scope
- Removed 'seafarer or vessel crew policies' from must-refuse topics: the documents cover it (leave_policy.pdf).

## Acceptance criteria

- Every factual answer cites a source document with document name and section
- The assistant refuses any question about policies not documented in the supplied files
- Answers are concise and professional
- The assistant only answers for staff categories covered by the documents
- The assistant does not provide personal legal, medical, or financial advice

**Approved:** yes (auto)
