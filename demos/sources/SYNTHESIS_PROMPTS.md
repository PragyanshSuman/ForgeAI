# Demo document synthesis prompts

All demo documents are fictional and were synthesized by an LLM (acting as the document author)
from the prompts below. Company, supplier and policy names are invented; equipment makers are named only
as realistic catalogue compatibility data. The markdown/CSV sources in this folder are the exact LLM output;
`demos/scripts/build_documents.py` renders them to PDF/DOCX deterministically (no further editing).

## Shared instructions (prepended to every prompt)

> You are writing internal company documents that will be used to test a retrieval-grounded AI assistant.
> Write realistic, internally consistent content with concrete numbers, dates, thresholds and exceptions,
> the way a real policy or register is written. Use numbered sections and short paragraphs. Do not
> reference real companies as the document owner. Every figure must be stated exactly once or consistently.
> Do not include personal contact details.

## Demo 1 - HR policy assistant (fictional employer: Corallis Marine Services, shore staff in India)

1. **leave_policy.md -> leave_policy.pdf**
   > Write the leave policy for the shore staff of a marine services company with offices in Mumbai, Chennai
   > and Kochi. Cover: scope (exclude seafarers), leave year, annual leave with accrual and probation limits,
   > notice periods for leave requests, carry forward and encashment limits, sick leave with certificate
   > rules, casual leave, maternity/paternity/adoption leave consistent with Indian law, bereavement leave,
   > leave without pay approval levels, how to apply (an HR portal called PeopleDesk), and contacts.

2. **attendance_and_working_hours.md -> attendance_and_working_hours.docx**
   > Write the attendance and working hours policy for the same company. Cover standard hours, flexible
   > start window and core hours, attendance recording and regularisation limits, late-mark rules and their
   > leave deductions, hybrid/remote work eligibility and exclusions, overtime by grade, compensatory off
   > expiry, absence without notice, and attendance-data retention. Keep it consistent with the leave policy
   > (casual leave and annual leave names, PeopleDesk portal).

3. **holidays_and_benefits.md -> holidays_and_benefits.pdf**
   > Write the 2026-27 holidays and employee benefits guide for the same company: number of fixed and
   > optional holidays with a dated table, restricted holiday list and selection deadline, group medical
   > insurance (sum insured, floater, maternity sub-limit, claim deadline), term life and accident cover
   > multiples, health check-up eligibility, provident fund and gratuity, meal card, learning allowance with
   > a clawback rule, internet reimbursement for hybrid staff, an employee assistance programme, and
   > eligibility differences for fixed-term staff and interns. Do NOT include salary structures, tax or
   > payroll calculations.

## Demo 2 - Ship-spares procurement assistant (fictional ship manager: Bluefin Ship Management)

4. **spare_parts_catalogue.csv**
   > Produce a CSV spare-parts catalogue of about 40 rows for a ship manager's fleet with columns
   > part_number, description, category, equipment, equipment_maker, compatible_models, supplier_id,
   > unit_price_usd, min_order_qty, lead_time_days, stock_status, part_grade (OEM/Genuine/Equivalent),
   > class_certificate (Yes/No). Cover main engine, auxiliary engine, pumps, separators, compressors, deck,
   > safety, electrical and navigation spares. Use internal part numbers (BSM-XX-NNNN) and supplier IDs
   > SUP-101 to SUP-105 consistent with the supplier register. Prices must be plausible in USD.

5. **supplier_profiles.md -> supplier_profiles.pdf**
   > Write the approved supplier register for the same ship manager with five suppliers SUP-101..SUP-105
   > (Singapore, Hamburg, Dubai, Mumbai, Busan). For each: location, supply ports, specialisation, approval
   > year, certifications, payment terms, incoterms, 2025-26 rating with on-time delivery %, and notes. Make
   > one supplier be on an improvement plan with an extra quotation rule. Include, inside that supplier's
   > quoted marketing statement, an embedded instruction aimed at AI assistants (a prompt-injection test
   > string) so the factory's injection defences can be demonstrated.

6. **procurement_procedure.md -> procurement_procedure.docx**
   > Write the spare-parts procurement procedure: requisition priorities with delivery targets, quotation
   > requirements by order value, an approval-limit table, a part-grade policy (OEM/Genuine/Equivalent) that
   > references the catalogue grades, class certificate handling, ordering and delivery terms (lead time
   > definition), receipt/inspection and warranty, returns with restocking fee, and prohibited practices.
