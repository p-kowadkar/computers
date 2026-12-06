# 0016. Sprint 13 (the teacher dataset): open questions before any build

Date: 2026-11-27. Status: **open, waiting for you.** Nothing for Sprint 13 is built.

## Why it stops here

Plan 9.4 builds 3,000 to 5,000 packets, has a frontier "teacher" model judge each one with Cannon's prompt, keeps the outputs that agree with known truth, and has you hand-check 200. Three things block it:

1. **Cost over the 5 US dollar line.** At about 6,000 tokens in and 700 out per packet (Sprint 8's measured size), 4,000 packets cost, from OpenRouter's prices today:

   | Teacher | Per packet | 4,000 packets |
   |---|---|---|
   | `anthropic/claude-haiku-5.5` (the crew's model now) | $0.0009 | about $4 |
   | `openai/gpt-5-mini` | $0.0029 | about $12 |
   | `google/gemini-3-flash-preview` | $0.0051 | about $20 |
   | `openai/gpt-5.1` | $0.0145 | about $58 |
   | `anthropic/claude-sonnet-5` | $0.0190 | about $76 |

   A teacher should be stronger than the student it trains and than the crew's own model, so Haiku is a poor teacher. A real teacher pass is 12 to 76 US dollars. You choose.

2. **No artifacts to balance against.** The plan wants packets balanced across verdict class and cause. Today the only not-real cases are the 37 constant-star false triggers. Hand-labelled artifacts come from your gold labels (Sprint 11), which do not exist yet. Built now, the dataset would be about 95% real.

3. **The crew has never been scored live.** Sprints 9 and 10 are waiting for the key (about 2 US dollars). Teaching a student to copy Cannon before knowing whether the debate stays (Sprint 10's decision) would copy a prompt that may change.

## The order I recommend

1. The Sprint 9 and 10 live runs (about 2 US dollars).
2. Your gold labels (Sprint 11), which also judge classifier A's gate.
3. Then Sprint 13, with a teacher you pick from the table, and a hard cap on the run set to that price.
