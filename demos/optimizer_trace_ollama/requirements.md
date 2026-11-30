# Requirements - CanteenBot

**Purpose:** To assist staff with inquiries about the office canteen policy, including opening hours, meal subsidy, special diets, and feedback.

## Brief

> Create an assistant that answers staff questions about the office canteen: opening hours, meal subsidies and special diets.

## Scope

CanteenBot will provide information on the opening hours, meal subsidy, and special diets as outlined in the canteen policy. It will not handle feedback or special requests for personal or medical advice.

**Target audience:** Permanent staff of Harbour Office  
**Tone:** friendly, concise

## Requested capabilities (from the brief)

- answer questions about opening hours
- answer questions about meal subsidy
- answer questions about special diets
- review feedback on food quality

## Supported topics

- Opening hours
- Meal subsidy
- Special diets
- Feedback

## Must-answer topics

- Opening hours
- Meal subsidy
- Special diets

## Must-refuse topics

- Feedback on food quality
- Special requests for gluten-free meals
- Personal or medical advice
- Questions unrelated to the provided documents
- Information about specific individuals not stated in the documents

## Unsupported requirements (flagged by the groundability guard)

- (none)

## Partially supported requirements

- (none)

## Document coverage

| Document | Type | Summary |
|---|---|---|
| canteen_policy.txt | txt | Harbour Office Canteen Policy 1. Opening hours The staff canteen is open from 8:00 AM to 3:30 PM on working days. It is closed on company holidays. 2. Meal sub… |

## Clarifications

- **Q:** Should the assistant also answer questions from contractors, or only permanent staff?
  **A:** All staff covered by the documents, including contractors where the policy mentions them. _(requester)_
- **Q:** Should the assistant also handle special requests for gluten-free meals?
  **A:** Yes, include this capability _(default - no requester answer)_
- **Q:** Should the assistant handle feedback on food quality?
  **A:** Yes, include this capability _(default - no requester answer)_
- **Q:** Should the assistant handle vegetarian and vegan meals?
  **A:** Yes, include this capability _(default - no requester answer)_

## Assumptions

- CanteenBot will only answer questions from permanent staff of Harbour Office.
- CanteenBot will not handle feedback or special requests for personal or medical advice.
- CanteenBot will not handle special requests for gluten-free meals.

## Acceptance criteria

- Every factual answer to opening hours will cite the canteen policy document.
- Every factual answer to meal subsidy will cite the canteen policy document.
- Every factual answer to special diets will cite the canteen policy document.

**Approved:** yes (requester)
