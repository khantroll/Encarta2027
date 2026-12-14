# Founding conversation — December 9, 2026

> Edited project record, preserving the technical substance of the conversation rather than an exact chat export. Personal hardware and unrelated private context omitted because the repository is public.

## User question
“Hypothetically, why amount of compute/space would we be looking at if we downloaded a copy of wikipedia, then tried to wrap it into something akin to Encarta 98/2000?”

## Discussion
Two approaches: wrap offline Wikipedia in an Encarta-style interface, or build a curated interactive multimedia encyclopedia. The latter is the goal.

Kiwix/libzim provides compressed offline Wikipedia, including search. Initial estimates for English Wikipedia: 14.4 GB introductions, 53 GB full text without images, 128 GB with compressed images; roughly 7.2 million articles. Encarta 2000 Deluxe had approximately 42,000 articles and nearly 20,000 multimedia items. These figures were discussion estimates and require validation against actual selected archives.

| Component | Planning storage (GB) |
|---|---:|
| Wikipedia with images | 128 |
| Supplemental indexes | 5–20 |
| Dictionary/thesaurus | 1–5 |
| Atlas | 10–40 |
| Timelines/structured data | 2–10 |
| Supplemental images | 20–50 |
| Audio | 5–20 |
| Video | 20–100 |
| Simulations/games | 2–10 |
| Application | 1–5 |
| Optional local AI | 5–20 |

Corrected sum: 199–408 GB. Target installed footprint 250–500 GB, preferably on a 1 TB SSD to accommodate updates. No complete Commons or OSM mirror.

Runtime estimates: basic 4 CPU cores, 4–8 GB RAM; multimedia 4–8 cores, 8–16 GB RAM, integrated graphics; optional local AI 16–32 GB RAM and 8–16 GB VRAM preferred. These are targets, not benchmarks.

## Product inspiration
Encarta's strength was exploration, not just articles: curated home page, subject browsing, atlas/globe, historical timelines, interactive scientific exhibits, dictionary, multimedia and MindMaze-style educational adventure. Implement original UI and assets rather than copying proprietary Encarta material.

Candidate foundations: Kiwix/libzim, Wikidata, Wikimedia Commons, Wiktionary, Wikisource, Project Gutenberg, Natural Earth, OpenStreetMap, MapLibre, CesiumJS, Three.js, PhET, SQLite/Tantivy, llama.cpp/Ollama. Verify each license and content redistribution obligation.

## Editorial strategy
Preserve original Wikipedia reference content and citations. Add a curated layer of perhaps 50,000–100,000 articles eventually, with learning aids, related exhibits, timelines and questions. AI is optional and cannot silently replace sourced content. At 3,000 input and 1,000 output tokens per article, 50,000 articles would require 200 million total tokens and 11.6 days of output generation alone at 50 tokens/sec; 100,000 would require 400 million tokens and 23.1 days. Whole-corpus enrichment is impractical on one worker (~4.6 years output-only for 7.2 million). Start small with reviewed pilots.

## Architecture
Local-first web application, optional Tauri desktop shell, shared presentation/knowledge engine, ZIM archives, structured metadata, multimedia library, geographic data, curated content and optional local LLM. Support desktop and household/school LAN deployments.

Potential editions: Standard ~150 GB; Deluxe ~250–500 GB; Reference Library ~500 GB–1 TB. Deluxe first, without mandatory AI. Optional future interoperability with SecondStarEd through stable reference links; independent products.

## Decision
Assistant recommendation: target Deluxe first with a 500 GB storage budget and no mandatory AI dependency, emphasizing discovery over a simple offline Wikipedia reader.

User: “I agree with that suggestion. I've created a repo called Encarta2027. Please put this conversation there. Then, create a structured build plan for me.”

The repository was later renamed from Encarta2027 to encyclopediaproject (December 14, 2026) to avoid using Microsoft's Encarta trademark.

See [BUILD_PLAN.md](BUILD_PLAN.md) for proposed implementation.
