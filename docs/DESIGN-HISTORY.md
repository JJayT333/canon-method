# Design history

Why the cards look the way they do. Each entry is a decision record: the date, what prompted it, what was decided, and what came of it.

The tool is the easy part of Canon. The card is the hard part. A card is only as good as its author's grasp of how software should be put together, so the learning is part of the system and is recorded here with it.

## Decision records

### 1. Learn from the product's own code
**Date:** August 13, 2026

**Context.** The product's share math could not store one third exactly, only very close to it. That is one of the most basic limits of how a computer holds a number, and it was an architecture problem, not a quick fix.

**Decision.** Learn the language by reading real functions in the product and then writing a small version, with a test as the grader. No made-up examples.

**Result.** Twelve Python lessons, all written by October 31, 2026.

### 2. Map a computer science core onto the product
**Date:** August 14, 2026

**Context.** The product had been held from early on to one rule: a number is computed once, and everything reads it from that one place. That rule turned out to have a name, single source of truth, and to be a central idea of software design. It had been enforced from title-work instinct before the name was known.

**Decision.** Take the technical core of a computer science degree and teach each subject from the place it already lives in the product's code, top down.

**Result.** Computer science lessons started August 18, 2026. A map of where each subject turns up in the code followed on November 1.

### 3. Check a card before any worker starts
**Date:** November 1, 2026

**Context.** Workers were being started on instructions that were incomplete or contradicted themselves, and the fault only showed after the work was done.

**Decision.** A program reads every card first and refuses a badly formed one.

**Result.** The first card checker.

### 4. Store every share as an exact fraction
**Date:** November 4, 2026

**Context.** Decision 1's problem was still open: close to one third is not one third.

**Decision.** Shares are stored and calculated as exact fractions.

**Result.** The one-third problem closed for good. (This one is a product decision. It is listed because it is where the learning began and where it came back as a design change.)

### 5. Run a post-mortem on the whole year
**Date:** December 1, 2026

**Context.** A year of building, across several codebases, with no single account of what went wrong and why. The part of Canon that writes cards was not robust enough.

**Decision.** Go back to the first commit, write up the failures as case studies, and score the cards Canon had run. In parallel, review Canon's own design.

**Result.** Architect Academy, built December 2 to 4, 2026 (contents below), and a written list of card improvements.

### 6. One rules page and one card form
**Date:** December 4 to 5, 2026

**Context.** The rules had grown too long to follow, and there was more than one card form.

**Decision.** Set the old rules aside. One page of rules for every model and every project. One card form, built from the earlier way of writing cards plus the improvements from decision 5. A separate completion checker.

**Result.** The rules page, the card form and the checkers in this repository.

### 7. One walk per job
**Date:** December 8, 2026

**Context.** A wave of repairs took far longer than it should have, because each part was being walked through in the running app separately.

**Decision.** Parts are proved by tests. The running app is walked once, on the joined result.

**Result.** New card checks drawn from that wave's mistakes.

### 8. Every refusal says how to fix it
**Date:** December 10, 2026

**Context.** A refused card said what was wrong but not what to do about it.

**Decision.** Each refusal prints its fix.

**Result.** Refusals are repaired in one pass.

## What a card requires, and where it was learned

| A card must state | What that takes | Academy module |
|---|---|---|
| Which files a worker owns and which it may not touch | Knowing where the seams are | 04: clean seams, envelopes, contracts between languages |
| What "done" means, with a proof for each outcome | Knowing what a test can show and what only a person at the screen can show | 07: the four-layer verification pyramid |
| How the job splits across workers running side by side | Knowing what collides | 05: concurrency, leases, idempotency, partial failure |
| What goes to the model and what stays in code | The model proposes and tested code decides | 00: the determinism split. 09: AI features inside software |
| Which model builds and which one reviews | Knowing how the models work and how they do on real jobs | 08: how AI models work. 10: multi-agent orchestration. The scoreboard |
| Nothing that makes it fail before work starts | Knowing how cards have failed before | The post-mortem and the scoreboard |

## Architect Academy: contents

- **Course, 12 modules:** blank-folder thinking; data modeling and single source of truth; types and state machines; storage engines and schema evolution; clean seams; concurrency; event sourcing; verification; how AI models work; AI features inside software; multi-agent orchestration; packaging, security and licensing.
- **Labs, 231 in five tracks,** each starting from a failing test: Python (12), TypeScript (10), computer science spine (15), computer science drills (50), annotated reading drills on the product's Python (144).
- **Reference:** about 2,200 annotated walkthroughs of the product's source files, searchable.
- **Post-mortem:** 25 case studies, each tied to a concept from Kleppmann's *Designing Data-Intensive Applications* and to a rule for day zero of the next project.
- **Scoreboard:** built from Canon's own record of card runs.
- **Launchpad:** eight yes-or-no questions that decide which safeguards a new project needs.

## Availability

The Academy, the lessons and the walkthroughs read the product's real source, so they are kept with that code and are not in this repository. What is here is the method they produced.
