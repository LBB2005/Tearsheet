# Model quality for Tearsheet's jobs: free/cheap and local models, late 2026

Research date: 9 Nov 2026. Every table below has its own date. Anything dated before about 1 July 2026 is marked **[pre-mid-2026]**. Quotes are kept to one short phrase per source; everything else is paraphrased.

What Tearsheet needs a model to do: (1) read 2k-25k tokens (sometimes 60k) and pull out evidence items, each citing paragraph IDs, with verbatim quotes that code checks character for character; (2) write short sentences that cite paragraph IDs and contain no numbers, only placeholders; (3) run a skeptic pass that marks unsupported claims. The baseline today is Claude Haiku 5.5 for extraction and Claude Sonnet 5.5 for drafting.

Naming check on the candidate list. These names were confirmed on at least one board: Gemini 3.8 Flash, 3.7 Flash, 3.6 Flash, 3.5 Flash, 3.5 Flash-Lite and 3.1 Flash-Lite Preview; Gemma 4 (E2B, E4B, 12B "Unified", 26B-A4B, 31B); Nemotron 3 Ultra (550B-A55B), Nemotron 3.5 Super VL (120B-A12B), Nemotron 3.5 Lightning, Nemotron 3 Nano (30B-A3B) and Nemotron 3 Nano 4B; DeepSeek V4-Flash, V4-Pro and V4.1-Flash (1017); Qwen3.5 (4B, 9B, 27B, 35B-A3B, 122B-A10B, 397B-A17B, Flash, Plus), Qwen3.6 (27B, 35B-A3B, Plus, Max Preview), Qwen3.7 (Plus, Max) and Qwen3.8 (27B, Max); GLM-5, 5.1, 5.2, 5.3 and 5.3-Flash; Kimi K2.5, K2.6, K3 and K3.1 Pro; MiniMax M2.5, M2.7, M3 and M3.1-Flash; Mistral Small 4, Medium 3.5 and Large 4; Granite 4.2 8B; gpt-oss-20b/120b; Llama 4 Scout/Maverick; Grok 4.1 Fast and Grok 4.7. Several cheap models that were not on the list keep showing up near the top and are worth adding: **OpenAI GPT-5.4 nano/mini**, **GPT-5.6 Luna**, **Ling 3.0/3.1 Flash**, **MiMo V2.5/V2.6** and **Inkling Small**.

---

## 1. Grounded summarization and hallucination rates (Vectara, FACTS, AA-Omniscience)

### Takeaway
On the most relevant board, Vectara's summarization hallucination leaderboard (updated 22 Oct 2026, articles up to about 24K words), the most faithful cheap or open 2026 models are **DeepSeek V4.1 Flash (4.2%)**, **Gemma 4 26B-A4B (5.2%)**, **GPT-5.4 nano (3.1%)** and **GPT-5.4 mini (5.5%)**. Gemini Flash-Lite, Qwen 3.5, GLM, Kimi, MiniMax, gpt-oss, Grok Fast and the newer Mistral models all hallucinate 2x to 5x more. Several key 2026 candidates have not been tested on it yet: Gemini 3.5/3.6/3.8 Flash, Qwen 3.6/3.8, MiniMax M3, Nemotron 3.5 and Claude Haiku/Sonnet 5.5.

### Cited Findings
**Vectara hallucination leaderboard, last updated 22 Oct 2026.** The judge is HHEM-2.3, Vectara's commercial model; HHEM-2.1-Open is the open version. The dataset is a private set of 7,700+ articles of about 50 to 24K words across news, tech, science, medicine, legal, business and other domains. The table also reports answer rate, meaning how often the model agreed to summarize. — [Vectara leaderboard (GitHub)](https://github.com/vectara/hallucination-leaderboard)

Candidate rows from that table (lower hallucination rate is better):

| Model | Hallucination rate | Answer rate | Notes |
|---|---|---|---|
| antgroup/finix_s1_32b | 1.8% | 99.5% | Best overall; finance-tuned 32B from Ant Group |
| openai/gpt-5.4-nano-2026-03-17 | 3.1% | 100% | Cheapest OpenAI tier; not on the original candidate list |
| google/gemini-2.5-flash-lite | 3.3% | 99.5% | Older (2025) model, still near the top |
| meta-llama/Llama-3.3-70B-Instruct-Turbo | 4.1% | 99.5% | Older |
| **deepseek-ai/DeepSeek-V4.1-Flash** | **4.2%** | 99.9% | Best 2026 candidate on the list |
| google/gemma-3-12b-it | 4.4% | 97.4% | Older Gemma |
| qwen/qwen3-8b | 4.8% | 99.9% | Older Qwen (2025) |
| ibm-granite/granite-4.0-h-small | 5.2% | 100% | Granite 4.2 is not listed |
| **google/gemma-4-26b-a4b-it** | **5.2%** | 99.8% | Best local-size 2026 candidate |
| openai/gpt-5.4-mini-2026-03-17 | 5.5% | 100% | |
| google/gemma-4-31b-it | 7.4% | 100% | |
| google/gemini-3.1-flash-lite-preview | 8.2% | 99.6% | |
| deepseek-ai/DeepSeek-V4-Pro | 8.6% | 97.2% | |
| MiniMaxAI/minimax-m2p5 | 9.1% | 98.2% | |
| zai-org/GLM-4.7-flash | 9.3% | 91.6% | |
| nvidia/Nemotron-3-Nano-30B-A3B | 9.6% | 99.6% | |
| anthropic/claude-haiku-4-5-20251001 | 9.8% | 99.5% | Previous Haiku; Haiku 5.5 is not listed |
| anthropic/claude-opus-5-5 | 9.9% | 99.7% | |
| zai-org/glm-5 | 10.1% | 99.7% | |
| qwen/qwen3.5-flash-2026-02-23 | 10.5% | 99.8% | |
| qwen/qwen3.5-35b-a3b | 10.5% | 99.8% | |
| anthropic/claude-sonnet-4-6 | 10.6% | 99.9% | Sonnet 5.5 is not listed |
| moonshotai/kimi-k2.6 | 10.8% | 99.7% | |
| qwen/qwen3.5-122b-a10b | 11.2% | 99.8% | |
| qwen/qwen3.5-27b | 12.1% | 99.8% | |
| MiniMaxAI/minimax-m2p7 | 12.9% | 99.4% | |
| google/gemini-3-flash-preview | 13.5% | 99.8% | |
| openai/gpt-oss-120b | 14.2% | 99.9% | |
| mistralai/mistral-3-large-2512 | 14.5% | 98.8% | |
| xai-org/grok-4-1-fast-non-reasoning / reasoning | 17.8% / 19.2% | 98.5% / 99.7% | |
| mistralai/ministral-3-14b-2512 / 8b / 3b | 19.4% / 21.7% / 24.2% | 99.6% / 99.1% / 74.3% | |
| mistralai/mistral-medium-2508 | 22.7% | 99.7% | |

Source for all rows: [Vectara leaderboard (GitHub)](https://github.com/vectara/hallucination-leaderboard)

- On the same Vectara table, bigger or more "reasoning" models are not more faithful. GPT-5.5 scores 9.3%, Gemini 3.1 Pro Preview 10.4%, Claude Opus 4.7 12.0%, GPT-5.6 Sol 12.4% and Gemini 4 Argon 12.1%. All are worse than DeepSeek V4.1 Flash or Gemma 4 26B-A4B. — [Vectara leaderboard](https://github.com/vectara/hallucination-leaderboard)
- **FACTS (Google DeepMind) [pre-mid-2026].** The FACTS Leaderboard suite (Dec 2025 paper, arXiv 2512.10791) wraps an upgraded Grounding v2, with improved judges, alongside Parametric, Search and Multimodal tests. In that paper, Gemini 3 Pro ranked first overall (FACTS 68.8, Grounding 69.0), and Grok 4 Fast had a Grounding score of 43.1. — [FACTS Leaderboard paper (arXiv)](https://arxiv.org/html/2512.10791v1); summary via [Moonlight review](https://www.themoonlight.io/review/the-facts-leaderboard-a-comprehensive-benchmark-for-large-language-model-factuality)
- The live FACTS leaderboard is hosted on Kaggle, but the page did not render its table for automated fetching. No 2026 Grounding scores could be pulled. — [Kaggle FACTS benchmark](https://www.kaggle.com/benchmarks/google/facts)
- The Gemini 3.8 Flash model card (2 Sep 2026) does **not** list FACTS Grounding, SimpleQA or MRCR. Its evals focus on agentic, finance, legal and science tasks. — [Gemini 3.8 Flash model card](https://deepmind.google/models/model-cards/gemini-3-8-flash/)
- **AA-Omniscience v1.1 (Artificial Analysis, Oct 2026).** This is a knowledge test, not a grounding test. It defines hallucination rate as incorrect / (incorrect + partial + not attempted), which measures how often a model guesses wrong instead of declining. The lowest hallucination rates shown were Gemini 4 Carbon (Medium) and Gemini 4 Argon (High) at 4%. Absolute values for the cheap models were not visible. The page shows only the v1-to-v1.1 change, for example DeepSeek V4.1 Flash −3.8, Gemini 3.8 Flash −6.3, Qwen3.8 27B +3.6 and Claude Haiku 5.5 +1.6. — [AA-Omniscience](https://artificialanalysis.ai/evaluations/omniscience)
- AA-Omniscience v1.1 makes up 15% of the AA Intelligence Index v5: 10% accuracy and 5% non-hallucination. — [AA Intelligence Index v5 article, 27 Oct 2026](https://artificialanalysis.ai/articles/artificial-analysis-intelligence-index-v5)

### Inferences
- Tearsheet's extraction job (summarize or extract strictly from a supplied 2k-25k-token text) is closest to what Vectara measures. Its document lengths, up to about 24K words, cover Tearsheet's usual range. That makes Vectara the most decision-relevant board here, with the caveat that it judges summaries, not exact-quote or paragraph-ID accuracy.
- Based on Vectara, the best faithfulness-per-dollar choices for a free or cheap extraction tier are **DeepSeek V4.1 Flash** (hosted; open MIT weights but far too big to run locally), **Gemma 4 26B-A4B** (runs locally, Apache 2.0) and **GPT-5.4 nano/mini** (hosted). Qwen 3.5, Gemini 3 Flash / 3.1 Flash-Lite, GLM-5, Kimi K2.6, MiniMax M2.x, gpt-oss-120b and Grok 4.1 Fast are roughly 2x to 4x worse at staying faithful on this board.
- Haiku 4.5 scores 9.8%, so Haiku 5.5 may sit in the same range. Haiku 5.5 itself is not tested, so this is uncertain. If so, DeepSeek V4.1 Flash and Gemma 4 26B-A4B could be *more* faithful than the current paid extractor on this metric. Tearsheet's own exact-quote check would have to confirm it.
- Vectara's finding that more reasoning does not mean more faithful suggests using these models in non-reasoning or low-effort mode for extraction.

### Gaps
- No Vectara rows for Gemini 3.5/3.6/3.7/3.8 Flash, Gemini 3.5 Flash-Lite, Qwen 3.6/3.8, GLM-5.1/5.2/5.3/5.3-Flash, MiniMax M3/M3.1, Nemotron 3.5 Super/Lightning, Nemotron 3 Ultra, Mistral Small 4 / Medium 3.5 / Large 4, Granite 4.2, Claude Haiku 5.5 or Sonnet 5.5.
- No 2026 FACTS Grounding numbers could be retrieved; the Kaggle table did not render. A 2026 blog claims top models reach about 74%, but that is unverified and does not match the paper. — [gipyeong-lee blog](https://gipyeong-lee.github.io/2026/04/23/FACTS-Grounding-A-new-benchmark-for-evaluating-the-factuality-of-large-language.en/)
- No public benchmark was found that tests **verbatim-quote fidelity** or **paragraph-ID citation accuracy**, which are Tearsheet's 29% quote-fail and citation checks. These need an in-house eval.

---

## 2. Long-context reading (AA-LCR, MRCR, LongBench v2, Fiction.LiveBench, RULER)

### Takeaway
Independent long-context tables for the cheap 2026 models were mostly out of reach: the full AA-LCR table did not load, Fiction.LiveBench returned no data, and BenchLM's MRCR rows were pending. What is available comes from vendors. **Gemma 4 31B scores far better than 26B-A4B at long range** (MRCR v2 8-needle at 128k: 66.4% vs 44.1%). DeepSeek V4.1 Flash reports a base-model LongBench-v2 of 45.2. Tearsheet's 2k-25k inputs are well within every candidate's context window. Real recall at 60k is the risk for the small and local models.

### Cited Findings
- **AA-LCR v1.1 (Artificial Analysis).** It uses 100 questions over 10k-100k-token documents, including financial reports, legal documents and academic papers. The top scores shown were Kimi K3 (Max) 88.7%, Step 5 Preview 88.3% and Kimi K3.1 Pro 86.3%. The page says it covers 27 of 596 models, but the full table was not available. — [AA-LCR](https://artificialanalysis.ai/evaluations/artificial-analysis-long-context-reasoning)
- AA-LCR v1.1 was **removed** from the Intelligence Index in v5 (27 Oct 2026), so v5 index scores no longer reflect long-context reading. — [AA Intelligence Index v5](https://artificialanalysis.ai/articles/artificial-analysis-intelligence-index-v5)
- **Gemma 4 model card** (technical report arXiv 2607.02770, Jul 2026), MRCR v2 8-needle 128k average: 31B 66.4%, 26B-A4B 44.1%, 12B Unified 43.4%, E4B 25.4%, E2B 19.1% (Gemma 3 27B: 13.5%). Context windows are 256K for 12B/26B/31B and 128K for E2B/E4B. — [Gemma 4 26B-A4B model card (HF)](https://huggingface.co/google/gemma-4-26b-a4b-it)
- **DeepSeek V4.1 Flash model card.** LongBench-V2 (EM, 1-shot) for the *base* model is 45.2, against 44.7 for V4-Flash-Base and 51.5 for V4-Pro-Base. MRCR and RULER are not reported. It supports up to 1M tokens of context. — [DeepSeek-V4.1-Flash (HF)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash)
- **Qwen3.6-35B-A3B [pre-mid-2026, Apr 2026].** It has 262,144 tokens of native context, extensible to about 1M with YaRN. The card does not report LongBench v2, RULER, MRCR or AA-LCR. — [Qwen3.6-35B-A3B (HF)](https://huggingface.co/Qwen/Qwen3.6-35B-A3B)
- **Qwen3.8 27B** is reported as released 14 Aug 2026 under Apache-2.0, with 262,144 tokens of native context. No LongBench figure was found. These figures come from a third-party summary of the card. — [morphllm](https://www.morphllm.com/qwen-3-8)
- The Gemini Flash MRCR figures come only from an aggregator. Gemini 3.7 Flash is listed at 97% on MRCR v2 64K-128K, Gemini 3.5 Flash at 26.6% on MRCR 1M, and Gemini 3.8 Flash as "Coming soon". Treat these with caution. — [BenchLM 3.7 vs 3.8 Flash](https://benchlm.ai/md/compare/gemini-3-7-flash-vs-gemini-3-8-flash.md); [BenchLM 3.5 vs 3.8 Flash](https://benchlm.ai/md/compare/gemini-3-5-flash-vs-gemini-3-8-flash.md)
- **Vals CorpFin v2** (credit agreements of 200+ pages; question setups include ~80-page "Shared Max Context" and "Max Fitting Context") is effectively a finance long-document test. Results are in Q4. — [Vals CorpFin](https://www.vals.ai/benchmarks/corp_fin_v2)

### Inferences
- For Tearsheet's 2k-25k inputs, raw context limits do not matter: every candidate supports 128K or more. What matters is faithful detail at 25k-60k. Gemma 4 26B-A4B, the most faithful local option on Vectara, drops sharply at 128k multi-needle (44%). Gemma 4 31B holds up better (66%). Inputs near 60k should therefore be chunked by section for the local models.
- Hosted Gemini Flash and DeepSeek V4.1 Flash are designed for 1M-token contexts, but no independent 2026 32k-128k scores for them could be verified.

### Gaps
- Could not retrieve the current Fiction.LiveBench table (the page gave no data to automated fetch), the Context Arena MRCR table, the full AA-LCR v1.1 table, or any 2026 RULER results for the candidates.
- No long-context scores were found for Nemotron 3.5 Super/Lightning, GLM-5.3-Flash, MiniMax M3/M3.1-Flash, Mistral Small 4 or Granite 4.2.

---

## 3. Structured output / JSON-schema reliability

### Takeaway
The 2026 research says strong models now nearly always produce *schema-valid* JSON. Getting the *values* right is the hard part (best value accuracy on text is 83%). Schema failures like Tearsheet's llama3.2:3b run are typical of small models and of running without constrained decoding. Several cheap hosted APIs (DeepSeek, GLM, MiniMax, most Qwen) reportedly offer only a JSON mode, without schema enforcement. No current, independent, per-model JSON-schema leaderboard for the 2026 candidates was found. The best proxies are BFCL v4 and tau2.

### Cited Findings
- **JSONSchemaBench [pre-mid-2026, Jan 2025].** Among open-source constrained-decoding engines, *guidance* had the highest schema compliance, and *Outlines* trailed, mainly because of timeouts. Closed providers reached high compliance partly by supporting only part of JSON Schema. — [JSONSchemaBench (arXiv 2501.10868)](https://arxiv.org/pdf/2501.10868)
- **Structured Output Benchmark (SOB) [pre-mid-2026, 28 Apr 2026].** It tested 21 models on text, image and audio sources, each record pairing a JSON schema with a ground-truth answer. Schema compliance was near-perfect, but the best exact leaf-value accuracy was 83.0% on text (67.2% image, 23.7% audio). The authors argue compliance alone is a poor measure of quality. Per-model rows were not retrieved. — [SOB (arXiv 2604.25359)](https://arxiv.org/abs/2604.25359)
- SO-Bench (visual structured output) found substantial schema-compliance gaps in 3B and 7B models. — via search summary of [arXiv 2511.21750](https://arxiv.org/pdf/2511.21750v1)
- According to a developer-oriented summary (18 Oct 2026; not independently verified), DeepSeek, Z.ai GLM, MiniMax's M-series and most Qwen models offer JSON mode without enforced schemas, and some Qwen models support JSON Schema mode. — [developersdigest](https://www.developersdigest.tech/blog/structured-outputs-across-ai-apis-2026)
- Liquid AI's **IFStruct v1.0** (2026) is a 2,000-prompt JSON/YAML compliance dataset under Apache 2.0. This comes from a dataset listing, and no model results were retrieved. — [hyper.ai](https://hyper.ai/en/datasets/53059)
- **BFCL v4 [pre-mid-2026].** The official page was last updated 12 Apr 2026 (bfcl-eval 2025.12.17), but its table did not load. — [BFCL](https://gorilla.cs.berkeley.edu/leaderboard.html). An aggregator snapshot (29 Jul 2026) has Qwen3.7 Max first at 75.0% and Qwen3.7 Plus at 72.9%. An earlier snapshot (Mar 2026) had Claude Opus 4.6 at 77.0%, GLM-5 at 70.8% and MiniMax M2.7 at 70.6%. — [BenchLM BFCL v4](https://benchlm.ai/benchmarks/bfcl-v4)
- **Gemma 4** tau2 tool-use scores (vendor-reported): 31B 76.9%, 26B-A4B 68.2%, 12B 69.0%, E4B 42.2%. The card describes the models as having native support for structured tool use, and HF's eval sidebar lists IFBench (prompt-level loose) at 72 for 26B-A4B. — [Gemma 4 model card](https://huggingface.co/google/gemma-4-26b-a4b-it)
- **Qwen3.6-35B-A3B** TAU3-Bench (vendor) is 67.2, against 68.4 for Qwen3.5-27B. — [Qwen3.6-35B-A3B (HF)](https://huggingface.co/Qwen/Qwen3.6-35B-A3B)

### Inferences
- The llama3.2:3b failure is consistent with the literature: small models without constrained decoding fail schemas. Two changes should help most: (a) move to a 12B-31B-class local model such as Gemma 4 12B/26B-A4B or a Qwen 27B/35B-A3B, and (b) enforce the schema at decode time with the local runtime's grammar or JSON-schema option (llama.cpp grammars, Ollama's `format` schema, or Outlines/guidance-style engines). This reasoning is mine and was not tested against Tearsheet's schema.
- For hosted cheap models that offer only JSON mode (reportedly DeepSeek, GLM, MiniMax), keep Tearsheet's validate-and-retry loop. Gemini and OpenAI APIs are the safer hosted choices when schema enforcement on the provider's side is required. Their exact schema-feature coverage was not verified here.
- Per SOB, passing the schema is not the bottleneck. Correct values (exact quotes, right paragraph IDs) are, so the 29% exact-quote failure rate is the metric to compare candidates on.

### Gaps
- No 2026 per-model JSON-schema compliance table (JSONSchemaBench-style) was found for the specific candidates, and BFCL v4's live table could not be loaded.
- No published constrained-decoding guarantees were verified for DeepSeek V4.1 Flash, GLM-5.3-Flash, MiniMax M3.1-Flash or Nemotron APIs.

---

## 4. Finance-specific results (Vals CorpFin, Vals Finance Agent, SEC-filing QA)

### Takeaway
On Vals CorpFin v2 (long credit agreements; Aug 2026; now archived as saturated), cheap models sit within a few points of the frontier. The leading cheap scores are **MiniMax-M3 68.1%** ($0.3/$1.2), **Grok 4 Fast Reasoning 66.9%** ($0.2/$0.5), Gemini 3 Flash 66.4%, Qwen 3.5 Flash 63.6% ($0.1/$0.4), Gemini 3.6 Flash 63.3%, DeepSeek V4 Flash 61.9% and GPT-5.4 Nano 61.2%. Local-class open models trail: gpt-oss-120b 58.2%, gpt-oss-20b 53.2%, Nemotron 3.5 Lightning 54.2%. On Vals Finance Agent (SEC-filing research with tools; June 2026), **Gemma 4 31B (50.8%, free)** is the best local-size model. gpt-oss-120b collapses to 21.5%.

### Cited Findings
- **Vals CorpFin v2, last updated 12 Aug 2026, archived** (the page says the benchmark "has saturated"). It has 858 expert-written questions over 43 private credit agreements of 200+ pages, judged by Claude Sonnet 4.5. — [Vals CorpFin](https://www.vals.ai/benchmarks/corp_fin_v2)

  | Model (cheap/open subset) | CorpFin acc. | Price in/out per 1M |
  |---|---|---|
  | (top: Claude Opus 5) | 73.19% | $5 / $25 |
  | Inkling Small | 69.62% | $0.3 / $1.2 |
  | Kimi K2.5 | 68.26% | $0.6 / $3 |
  | MiniMax-M3 | 68.10% | $0.3 / $1.2 |
  | Grok 4 Fast (Reasoning) | 66.90% | $0.2 / $0.5 |
  | Kimi K2.6 | 66.74% | $0.95 / $4 |
  | Gemini 3 Flash (12/25) | 66.43% | $0.5 / $3 |
  | GLM 5.2 | 66.12% | $1.4 / $4.4 |
  | Grok 4.1 Fast (Reasoning) | 65.97% | $0.2 / $0.5 |
  | Nemotron 3 Ultra | 65.46% | — |
  | DeepSeek V4 Pro 0813 | 65.42% | $1.32 / $3.96 |
  | Qwen 3.5 Plus | 65.31% | $0.4 / $2.4 |
  | Gemini 3.5 Flash | 64.69% | $1.5 / $9 |
  | GPT-5.6 Luna | 64.22% | $0.2 / $1.2 |
  | Qwen 3.5 Flash | 63.56% | $0.1 / $0.4 |
  | Gemini 3.6 Flash | 63.33% | $0.75 / $3.75 |
  | Qwen 3.6 27B | 62.31% | $0.6 / $3.6 |
  | Ling 3.0 Flash | 61.93% | $0.075 / $0.22 |
  | DeepSeek V4 Flash 0731 | 61.85% | $0.3 / $1.2 |
  | GPT 5.4 Nano | 61.19% | $0.2 / $1.25 |
  | MiniMax-M2.7 | 61.19% | $0.3 / $1.2 |
  | Mistral Large 3 | 61.03% | $0.5 / $1.5 |
  | Gemini 3.5 Flash Lite | 60.68% | $0.3 / $2.5 |
  | Claude Haiku 4.5 (Thinking / Non) | 60.61% / 60.30% | $1 / $5 |
  | Gemini 3.1 Flash Lite Preview | 59.36% | $0.25 / $1.5 |
  | Mistral Medium 3.5 | 58.78% | $1.5 / $7.5 |
  | GPT OSS 120B | 58.24% | $0.15 / $0.6 |
  | Nemotron 3.5 Lightning | 54.23% | $0.05 / $0.2 |
  | GPT OSS 20B | 53.15% | $0.07 / $0.3 |
  | Grok 4.1 Fast Non-Reasoning | 52.49% | $0.2 / $0.5 |
  | Llama 4 Maverick / Scout | 49.73% / 46.78% | $0.22/$0.88; $0.18/$0.59 |
  | Command A (Cohere) | 45.96% | $2.5 / $10 |

  Gemma 4 does not appear on CorpFin. DeepSeek V4.1 Flash, Gemini 3.8 Flash, GLM-5.3-Flash and Claude Haiku/Sonnet 5.5 are also absent, probably because the benchmark was archived before or around their releases. — [Vals CorpFin](https://www.vals.ai/benchmarks/corp_fin_v2)
- **Vals Finance Agent v1.1, last updated 4 Jun 2026 [pre-mid-2026].** It has 537 questions in which an agent researches SEC filings with EDGAR search, web search, a parser and a retrieval tool; the primary metric is accuracy on 337 private test questions. Selected rows: DeepSeek V4 60.39% ($0.59/test); GLM 5.1 57.66% ($0.29); Kimi K2.6 57.06% ($0.49); Qwen 3.6 Plus 54.63% ($0.15); GPT 5.4 Mini 53.41%; Grok 4.1 Fast (Reasoning) 52.45% ($0.06); **Gemma 4 31B IT 50.79% (free)**; MiniMax-M2.7 48.40%; GPT 5.4 Nano 47.80% ($0.01); Gemini 3 Flash 47.60%; Claude Haiku 4.5 (Thinking) 46.93%; Gemini 3.1 Flash Lite Preview 46.12% ($0.07); Mistral Medium 3.5 46.11%; Qwen 3.5 Flash 45.64% ($0.05); **GPT OSS 120B 21.54%**; Mistral Large 3 18.05%; Command A 4.23%. The top score was Claude Opus 4.7 at 64.37%. — [Vals Finance Agent](https://www.vals.ai/benchmarks/finance_agent)
- The **Gemini 3.8 Flash model card** (2 Sep 2026, vendor-reported) cites "Vals Finance Agent v2" at **61.4%** for 3.8 Flash and 59.0% for 3.7 Flash, both above Claude Sonnet 5 (53.9%) and GPT-5.6 Terra (54.4%) in Google's table. It also reports GDP.PDF all-pass at 35.0% (3.8 Flash) vs 34.0% (3.7 Flash). — [Gemini 3.8 Flash model card](https://deepmind.google/models/model-cards/gemini-3-8-flash/)
- The best model on Vectara is a finance-tuned 32B model (antgroup/finix_s1_32b) at 1.8% hallucination. — [Vectara leaderboard](https://github.com/vectara/hallucination-leaderboard)

### Inferences
- CorpFin's tight spread (most 2026 cheap models score 60-68%) suggests that reading comprehension of finance documents no longer separates the candidates much. Faithfulness (Q1) and exact-quote compliance are better tie-breakers.
- Finance Agent rewards tool use and multi-step research, which Tearsheet does not ask of the model, so it is only partly relevant. Even so, gpt-oss-120b's collapse to 21.5% and Gemma 4 31B's 50.8% point the same way as Vectara: Gemma 4 is the stronger open choice for this domain.
- Gemini 3.8 Flash's Finance Agent v2 figure is vendor-reported and could not be confirmed on the Vals site, where the v2 URL returned 404.

### Gaps
- The Vals Finance Agent v2 leaderboard could not be found or fetched. FinanceBench (Patronus) results for 2026 models were not retrieved, and no 2026 SEC-filing QA benchmark with independent results for Gemma 4, Qwen 3.6/3.8 or DeepSeek V4.1 Flash was found.
- The "Inkling Small" maker could not be identified from the CorpFin page.

---

## 5. General capability snapshots: AA Intelligence Index v5 and LMArena

### Takeaway
On Artificial Analysis's new Intelligence Index v5 (27 Oct 2026; agentic-heavy, so scores are not comparable with v4), **Claude Haiku 5.5 (max) at 36 still beats every cheap or open candidate**. Next come DeepSeek V4.1 Flash (max) 33, GLM-5.3 (max) 32, Gemini 3.8 Flash (high) 31, MiniMax M3.1-Flash 29 and GLM-5.3-Flash 28. Local-size models score very low on v5: Gemma 4 31B 4, gpt-oss-120b 4, Mistral Small 4 4, Granite 4.2 8B 5. On LMArena text (9 Nov 2026), **Gemini 3.8 Flash ranks #9 overall (1497)**, above Claude Opus 5. The best cheap open models are DeepSeek V4.1-Flash (#37) and GLM-5.3-Flash (#40). Gemma 4 31B is at #78, ahead of Claude Haiku 5.5 (High) at #131.

### Cited Findings
- **AA Intelligence Index v5, released 27 Oct 2026.** It is made of nine evals: Knowledge Work 25% (AA-Briefcase, AutomationBench-AA, GDP.pdf), Coding 25% (FrontierCode 2.0, Terminal-Bench 4.0), Science 25% (Terminal-Bench-Science, CritPt v2) and General 25% (AA-Omniscience v1.1, HLE-Diamond). AA-LCR was dropped. About 60% now uses private or held-out sets. The open-weights gap to the leader widened from 3 points (v4.3) to 12. The leaders are Claude Opus 5.5 (max) 58, GPT-6 Astra (max) 57 and GPT-6.1 Sol (max) 55. The best open-weights models are Kimi K3.1 Pro at 46 (weights not yet released) and DeepSeek V4.1 Flash (max) and GLM-5.3 (max) at about 32-33. Claude Haiku 5.5 (max) at 36 beats both. — [AA v5 article](https://artificialanalysis.ai/articles/artificial-analysis-intelligence-index-v5)
- **AA leaderboard rows** (fetched 9 Nov 2026; v5 scale; cost and time are per Intelligence Index task). — [AA models leaderboard](https://artificialanalysis.ai/leaderboards/models)

  | Model | Context | AA v5 index | Cost/task | Time/task |
  |---|---|---|---|---|
  | Claude Sonnet 5.5 (max / xhigh / high / medium / low) | 1M | 55 / 50 / 42 / 31 / 26 | $10.02 / $4.09 / $1.64 / $0.78 / $0.51 | |
  | Claude Haiku 5.5 (max / xhigh / high / medium / low) | 1M | 36 / 35 / 30 / 25 / 19 | $0.41 / $0.25 / $0.16 / $0.09 / $0.04 | |
  | Kimi K3.1 Pro | 1M | 46 | $3.68 | 37.6 min |
  | Grok 4.7 (xhigh / high / low) | 500k | 35 / 35 / 31 | $7.77 / $6.18 / $2.92 | |
  | Qwen3.8 Max (0902) | 984k | 34 | $10.02 | 60.6 min |
  | DeepSeek V4.1 Flash 1017 (max / high / non-reasoning) | 1M | 33 / 29 / 19 | $0.60 / $0.46 / $0.43 | 16.0 / 12.5 / 8.4 min |
  | GLM-5.3 (max) | 1M | 32 | $5.01 | 29.5 min |
  | Gemini 3.8 Flash (high / medium / low) | 1M | 31 / 30 / 23 | $7.77 / $6.26 / — | 14.8 / 12.2 min |
  | MiniMax-M3.1-Flash | 1M | 29 | $0.49 | 14.4 min |
  | GLM-5.3-Flash | 1M | 28 | $0.58 | 44.9 min |
  | Mistral Large 4 (high) | 1M | 26 | $2.06 | 12.5 min |
  | DeepSeek V4 Pro 0813 (max) | 1M | 23 | $1.77 | |
  | Qwen3.8 27B (xhigh / medium / low / non-reasoning) | 256k | 20 / 17 / 16 / 10 | $3.53 / $2.16 / $1.91 / $3.77 | |
  | MiniMax-M3 | 1M | 19 | $1.29 | |
  | Nemotron 3.5 Super VL | 1M | 14 | $0.52 | |
  | Gemini 3.5 Flash-Lite | 1M | 12 | $0.69 | 1.7 min |
  | Nemotron 3 Ultra | 262k | 12 | $2.23 | |
  | Nemotron 3.5 Lightning | 1M | 6 | $0.31 | |
  | Granite 4.2 8B | 131k | 5 | $0.04 | |
  | Gemma 4 31B (reasoning) | 256k | 4 | — | |
  | Mistral Small 4 | 256k | 4 | $0.04 | |
  | gpt-oss-120b (high) | 131k | 4 | $0.35 | |
  | Nemotron 3 Nano 4B | 262k | 2 | — | |

  Gemma 4 26B-A4B / 12B / E4B, Qwen3.6 35B-A3B, Qwen3.5 variants, Nemotron 3 Nano, Llama 4 Scout/Maverick and Gemini 3.6 Flash / 3.1 Flash-Lite had no visible v5 score, probably because they had not been re-run on v5 yet. — [AA models leaderboard](https://artificialanalysis.ai/leaderboards/models)
- Artificial Analysis warns that index scores should not be compared across versions. — via [layer3labs guide](https://www.layer3labs.io/guides/artificial-analysis-intelligence-index-v5)
- **LMArena (now arena.ai) text leaderboard, updated 9 Nov 2026** (9.1M votes, 421 models). The top is Gemini 4 Carbon (High) 1526, Gemini 4 Argon 1522 and Claude Opus 5.5 (High) 1506. Candidate positions (rank, Elo-style score): Gemini 3.8 Flash (High) #9, 1497; Gemini 3.7 Flash #16, 1489; Kimi K3 (Max) #19, 1487 (top open model, custom license); Gemini 3.6 Flash #25, 1483; GLM-5.3 (Max) #26, 1483; Gemini 3.5 Flash #31, 1478; DeepSeek V4.1-Flash (Max) #37, 1475 (MIT); GLM-5.3-Flash #40, 1474 (MIT); Claude Sonnet 5.5 (xHigh) #46, 1472; Kimi K2.6 #61, 1461; Gemini 3.5 Flash-Lite #75, 1455; Gemma 4 31B #78, 1452 (Apache 2.0); Gemma 4 26B-A4B #101, 1437; MiniMax M3 #104, 1436; DeepSeek V4-Flash #105, 1436; Qwen3.8-27B #112, 1433 (Apache 2.0); Gemini 3.1 Flash-Lite Preview #113, 1433; Grok 4.1 Fast (Reasoning) #116, 1431; Mistral Medium 3.5 #121, 1427; Nemotron 3 Ultra #122, 1426; Mistral Large 4 #129, 1423; Claude Haiku 5.5 (High) #131, 1422; Nemotron 3.5 Super VL #143, 1415. gpt-oss and Llama were below the visible cutoff (rank 151). — [arena.ai text leaderboard](https://arena.ai/leaderboard/text)

### Inferences
- **Neither general index measures Tearsheet's jobs well.** AA v5 is now mostly agentic coding and science work and has dropped long-context reading. LMArena measures chat preference. Both still give a rough general-strength ordering for the drafting and skeptic passes, which need judgment.
- **Cross-benchmark shortlist for Tearsheet's free/cheap tier** (my synthesis of Q1-Q5):
  - *Extraction (faithfulness first):* DeepSeek V4.1 Flash (hosted; Vectara 4.2%, AA v5 33 at max, about $0.4-0.6 per AA task) is the strongest all-round cheap candidate. GPT-5.4 nano/mini (Vectara 3.1% / 5.5%) are the cheapest faithful hosted alternatives. **Gemma 4 26B-A4B** (Vectara 5.2%) is the best local option.
  - *Drafting and skeptic pass (judgment):* Gemini 3.8 Flash ranks highest on general preference (#9) and reports strong finance-agent results, but its AA v5 cost per task at high effort ($7.77) is far above DeepSeek V4.1 Flash or MiniMax M3.1-Flash. GLM-5.3-Flash and MiniMax M3.1-Flash are mid-priced alternatives. None has been tested on Vectara.
  - *Avoid for faithfulness-critical extraction:* Grok 4.1 Fast (17.8-19.2% Vectara), Mistral Medium 2508 and the Ministral 3 line (19-24%), gpt-oss-120b (14.2%; and 21.5% on Finance Agent), and Gemini 3 Flash Preview (13.5%).
- Claude Haiku 5.5 remains stronger in general capability (AA v5) than every cheap or open option. A free tier will likely give up some judgment quality but not necessarily faithfulness.

### Gaps
- AA v5 scores for Gemini 3.6 Flash, Gemini 3.1 Flash-Lite, Gemma 4 26B-A4B/12B/E4B and Qwen3.6 35B-A3B were not shown. AA's blended price and output-speed columns were not in the fetched view, which showed per-task cost instead.
- No 2026 Cohere model and no newer OpenAI open-weights model beyond gpt-oss-20b/120b appeared on any board fetched. Llama's newest listed models are still Llama 4 Scout/Maverick.

---

## 6. Local use on a 24 GB Apple Silicon Mac

### Takeaway
The realistic local candidates on 24 GB are **Gemma 4 26B-A4B** (4-bit MLX peaked at 14.7 GB in a community run on an M4 Pro 24 GB, with about 600-730 tokens/s prompt processing at 4k-8k), **Gemma 4 12B** (comfortable) and possibly **Qwen3.8 27B** or **Gemma 4 31B** dense at 4-bit, which are tight and slower to prefill. Qwen3.6-35B-A3B at 4-bit is borderline on 24 GB. DeepSeek V4.1 Flash (763B), GLM-5.x, Kimi, MiniMax M3 and Nemotron 3 Ultra / 3.5 Super cannot run locally. Expect roughly 30-60+ seconds to read a 20k-token prompt with Gemma 4 26B-A4B; this is an extrapolation, not a measured figure.

### Cited Findings
- **Gemma 4 sizes:** E2B 2.3B effective (5.1B with embeddings), E4B 4.5B effective (8B with embeddings), 12B Unified 11.95B dense, 31B 30.7B dense, 26B-A4B MoE 25.2B total / 3.8B active (8 of 128 experts plus 1 shared). The card says the MoE runs almost as fast as a 4B model. The license is Apache 2.0 (per LMArena listing). — [Gemma 4 model card](https://huggingface.co/google/gemma-4-26b-a4b-it); [arena.ai](https://arena.ai/leaderboard/text)
- **Measured on an M4 Pro 24 GB** (oMLX community benchmark, Gemma 4 26B-A4B): 20-core GPU at 4k context gave 726.7 prompt-processing tok/s, 57.8 generation tok/s, a 5.6 s time to first token and 14.7 GB peak memory. A 16-core M4 Pro at 8k context gave 608.7 PP tok/s, 48.5 TG tok/s and a 13.5 s time to first token. These are community runs, and the engine details are unclear. — [oMLX community benchmark](https://omlx.ai/benchmarks/sy2leqan) (via search summary); another run at [omlx.ai/benchmarks/j3tlbxoa](https://omlx.ai/benchmarks/j3tlbxoa)
- One "can it run" site estimates about 22.5 GB for Gemma 4 26B-A4B at Q4_K_M, and about 17.3 GB usable memory on an M4 Pro 24 GB. The 22.5 GB figure conflicts with the measured 14.7 GB peak for 4-bit MLX above. — [willitrunai](https://willitrunai.com/es/can-run/gemma-4-26b-a4b-on-m4-pro-24gb); contradicted by [oMLX benchmark](https://omlx.ai/benchmarks/sy2leqan)
- **Qwen3.6-35B-A3B:** 35B total / 3B active, 262K native context [pre-mid-2026, Apr 2026]. — [Qwen3.6-35B-A3B (HF)](https://huggingface.co/Qwen/Qwen3.6-35B-A3B). The 4-bit MLX build on an M3 Ultra processed 2,510 prompt tok/s and generated 90.1 tok/s at 4k context; this was a much bigger machine and is a community figure. — via search summary of [omlx.ai](https://omlx.ai/benchmarks/tbdf5edn). On the earlier Qwen3.5-35B-A3B, one M1 Max user found prefill was 94% of total response time at 8.5K context. — via search summary of [reddit snapshot](https://reddit.sentinel-team.org/posts/1tesnpo/snapshots/2026-05-16T17%3A37%3A42.073461Z)
- **Qwen3.8 27B:** dense, Apache-2.0, reportedly released 14 Aug 2026 with 262K context. On AA v5 it scores 20 (xhigh) and 10 (non-reasoning); on LMArena it ranks #112. — [morphllm](https://www.morphllm.com/qwen-3-8); [AA](https://artificialanalysis.ai/leaderboards/models); [arena.ai](https://arena.ai/leaderboard/text)
- **Non-local models:** DeepSeek V4.1 Flash has 763B params on the Hub (the card text says a 552B backbone), with 8B active in prefill and 16B in decode, under MIT. — [DeepSeek-V4.1-Flash (HF)](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash). Nemotron 3 Ultra is 550B-A55B and Nemotron 3.5 Super VL is 120B-A12B. — [arena.ai](https://arena.ai/leaderboard/text)
- **Quality of the local-size options on the relevant boards:** Gemma 4 26B-A4B has a Vectara hallucination rate of 5.2% and MRCR 128k of 44.1%. Gemma 4 31B has a Vectara rate of 7.4%, MRCR 128k of 66.4% and a Finance Agent score of 50.8%. Qwen3.5-35B-A3B has a Vectara rate of 10.5%, Qwen3.5-27B 12.1%, Qwen 3.6 27B scores 62.3% on CorpFin, and Nemotron 3 Nano 30B-A3B has a Vectara rate of 9.6%. gpt-oss-20b scores 53.2% on CorpFin. — [Vectara](https://github.com/vectara/hallucination-leaderboard); [Gemma 4 card](https://huggingface.co/google/gemma-4-26b-a4b-it); [Vals Finance Agent](https://www.vals.ai/benchmarks/finance_agent); [Vals CorpFin](https://www.vals.ai/benchmarks/corp_fin_v2)

### Inferences
- **Best local pick for Tearsheet: Gemma 4 26B-A4B at 4-bit (MLX or llama.cpp), non-reasoning mode, with schema-constrained decoding.** It has the lowest hallucination rate of any 24 GB-runnable 2026 model on Vectara, fits in memory, and is fast because only 3.8B parameters are active. Its weakness is multi-needle recall at very long range (44% at 128k), so 60k inputs should be split by section.
- **Prompt timing (extrapolation):** at about 600-730 tok/s prefill measured at 4k-8k, a 20k-token prompt takes about 30 s at best. Prefill throughput usually falls as context grows, so 40-60+ s is a realistic estimate on an M4 Pro, plus output time at roughly 50 tok/s. This is extrapolated, not measured at 20k. Dense 27B/31B models will prefill several times slower than the 3.8B-active MoE.
- **Fit (rough estimates: params × about 0.55-0.6 bytes at 4-bit, plus KV cache):** Gemma 4 12B is about 7-8 GB and comfortable. Gemma 4 26B-A4B is about 14-16 GB and fits (measured 14.7 GB at 4k). Qwen3.8 27B and Gemma 4 31B are about 16-19 GB and tight once a 20k KV cache is added. Qwen3.6-35B-A3B is about 19-21 GB and probably too tight on 24 GB without a 3-bit quant. These numbers are estimates, not measurements.
- Compared with the failed llama3.2:3b, every 12B+ Gemma 4 or Qwen 3.x model should be a large step up in schema adherence, especially with constrained decoding. This should be confirmed with Tearsheet's own eval set.

### Gaps
- No measured 20k-token prefill times on a 24 GB M-series Mac were found for any candidate, and no direct llama.cpp vs MLX long-prompt comparison exists on this hardware.
- Vectara has no entry for Gemma 4 12B or Qwen 3.6/3.8 27B, so the faithfulness of the smaller and denser local options is unmeasured.
- Community benchmark pages (oMLX, willitrunai, llmcheck) have unclear methods, and some of the figures came from search summaries, not fully fetched pages.
