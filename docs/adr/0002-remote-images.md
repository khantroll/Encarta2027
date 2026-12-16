# ADR 0002 — Images hosted on other sites
Date: 2026-12-16. Status: adopted by Jeffrey (owner decision, 2026-12-16). Not implemented yet.

## Context
Some article pages reference images hosted on another site, for example a photo of Tsar Nicholas II hosted at National Geographic. Since E07 the sanitiser removes any remote image `src`/`srcset`, so the browser never contacts that site, but the reader is left with a blank spot and the original address is discarded. The downloaded local sources the project plans to install (Wikipedia archives, and later the licensed supplemental image library from Wikimedia Commons, P4) often include pictures of the same subject.

Relevant principles in [BUILD_PLAN.md](../BUILD_PLAN.md): preserve sourced content; no silent rewriting; offline by default after content installation; block remote requests. [THREAT_MODEL.md](../THREAT_MODEL.md) requires that no request tells a third party which article is open.

## Decision
When an article image is hosted on another site:
1. **Never fetch the remote image by default**, even if the machine is online. This keeps the offline and privacy rules.
2. **Keep the removed image's details.** When the sanitiser removes a remote image, it keeps the original address and alt text as inert metadata on the element. That address is never contacted.
3. **Same file stored locally.** If the same file is stored in an installed local source, show that local copy.
4. **Solid match to a local picture of the same subject.** Otherwise, if a local picture of the same subject is a solid match (the article is about that subject, or the caption or alt text names it and links to its article), show that local picture with its own credit and a visible note that it is a substitute, not the original image. Never present a substitute as the original. This respects "preserve sourced content" and "no silent rewriting".
5. **Otherwise, a placeholder.** Show a placeholder with the alt text, saying the picture is not available offline.
6. **Until provenance exists, the placeholder.** Matching and credits depend on the E09 provenance schema (#9). Until that exists, the placeholder (step 5) is the behavior.

## Open note (not decided)
The article media strip planned in [PHASE_0_SPIKE.md](../PHASE_0_SPIKE.md) (Workstream B) is another possible place to show extra local pictures of a subject. This decision allows a labeled substitute in the image spot itself; it does not decide whether the media strip is also used.

## Consequences
- Later work must make the sanitiser keep the original address and alt text as inert metadata, and must add the local lookup, matching and placeholder. No application code changes with this record.
- Any substitute must carry provenance, license and attribution, which E09 defines, and pass the rule that assets with unknown rights are rejected.
- An explicit opt-in to load a remote image is not part of this decision.
