# ADR 0003 — Visual direction preference (styled mockups)
Date: 2026-12-16. Status: preference recorded from Jeffrey (owner, 2026-12-16). Not implemented. Not a Gate B approval.

## Context
E08 (issue #8, draft PR #22) delivers low-fidelity wireframes and a navigable UI shell. The E08 wireframes are plain layout sketches on purpose. After comparing them with the updated look of the similar project [Encyclopedia 2000](https://github.com/sburton0/encyclopedia-2000), the suggested direction was to keep the E08 layout and give it an updated visual style of its own, without copying Encyclopedia 2000's design or Encarta's look.

Styled mockups of the home page and the article page were then prepared in that direction. They keep the E08 layout and use:
- a dark warm top bar;
- a warm cream reading page;
- a picture-led home page, with a large feature picture and picture-led subject tiles;
- article side panels with a restrained subject color.

The mockup pictures were original drawings made for the mockup, and mock content was labeled as mock. The mockup images were shown locally only and are not committed to this repository.

## Recorded preference
On 2026-12-16 Jeffrey reviewed the styled mockups and said: "I misundestood the presentation. I like that you showed me. Record that I like the mockup."

This records a preference for that updated visual direction on top of the E08 layout.

## What this does not decide
- It is **not** approval to merge E08 draft PR #22.
- It does **not** pass Gate B (owner approval of the E08 wireframes, issue #8). Gate B remains open unless Jeffrey approves it separately.
- It does not decide details of the style (exact colors, type, spacing, other pages) or authorize implementing it in the app.

## Consequences
- No application code, styles or workflow files change with this record.
- Later styling work can use this direction as the starting point, subject to Jeffrey's review.
