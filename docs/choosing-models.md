# Choosing a builder and a reviewer

Start with the pair the owner names. Otherwise pick a builder sufficient for the task's hardest failure mode, never below it, and a reviewer from a different vendor. Record the pair and a one-line reason in the card's Scope. Once the builder returns, the original card and the candidate go to the reviewer automatically.

The card checker knows these short names. A full model id works too.

| Short name | Model id | Vendor |
|---|---|---|
| Sol | gpt-6.2-sol | OpenAI |
| Astra | gpt-6.2-astra | OpenAI |
| Opus | claude-opus-5-5 | Anthropic |
| Fable | claude-fable-5-2 | Anthropic |
| Carbon | gemini-4-carbon-high | Google |

| Work | A pairing that has held up |
|---|---|
| Python, storage, data processing and bounded repairs | Sol builds. Opus reviews. |
| Screens and operator workflows | Opus builds. Sol or Astra reviews. |
| Cross-cutting architecture and joined work | One model joins. Astra and Fable review the joined result together. |

## Why the reviewer is always a different model

A model reviewing its own work tends to agree with it. A model from another vendor was trained differently and fails differently, so it catches what the builder could not see. The reviewer starts in a fresh read-only session with only the card and the candidate, and tries each outcome before it reads the builder's own account.

## Keeping this page honest

These pairings came from reading the outcome of first reviews in the owner's own record, where each builder's return is stored beside the reviewer's verdict. Those counts are verdicts on different assignments and cannot rank the models against each other. When a later review changes a choice, change this page and say what happened.

The owner names the coordinator for joined work. There is no default, and Astra never coordinates (`AGENTS.md` rule 9).
