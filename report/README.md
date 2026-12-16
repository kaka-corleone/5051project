# Speech Retrieval and Visual Search Budgets in Video Question Answering

The bundled evidence covers 100 Video-MME videos and 300 questions. Speech retrieval raised the recorded score from 193 to 208. With speech enabled, the unique-frame policy kept 208 correct while reducing submissions from 1,197 to 956. Logical QA tokens rose 1.56%. These are paired differences in one run.

## Rebuild the paper

Use report.tex as the main document. The unmodified neurips_2024.sty comes from the supplied course template. The .tex file selects final mode and replaces the NeurIPS conference notice with the course name. Edit team.tex to supply author names, individual roles and effort shares. The included plots and main_rows.tex allow compilation without Python. BibTeX uses refs.bib.

    tectonic report.tex

The tested environment is Conda vla_data, Tectonic 0.17.0. The first build on another machine may need access to the TeX resource bundle. A standard LaTeX editor can instead run LaTeX, BibTeX and LaTeX twice.

## Recompute the results

From this directory with Python 3.10, NumPy 2.2.6 and Matplotlib 3.10.9, run

    python analyze.py --figures

This command regenerates all three table bodies in main_rows.tex, pipeline.pdf and contrasts.pdf. It prints the paired changes, 20,000 video bootstrap intervals, duration strata, error counts and policy sensitivity. It requires no GPU, API key or video downloads. To regenerate the tables and compile in one command, use

    python analyze.py --figures && tectonic report.tex

The bootstrap draws videos with replacement, retaining four predictions for each question and three questions for each selected video. We use one NumPy default_rng(5051) stream, in order for all, new, prior, short, medium and long cohorts. Intervals describe this empirical video mix. Frozen routing ranks stay fixed. Model generation is not rerun.

## Scope and provenance

- scores.csv contains 1,200 condition-level records from the December 11, 2026 unique-frame comparison. A dash is a missing answer. The prior flag denotes development exposure. The budget column is the question's assigned FR tier, only enforced in the two FR arms. The old columns preserve the earlier submission policy. Times are logical API seconds and include reused calls.
- ledgers.csv contains aggregate unique frames, logical tokens, historical price estimates and calls. Unique-frame totals come from report_extra_metadata.json. They cannot be reconstructed from per-question submission counts alone.
- export.py is optional. It builds the two CSVs from the original server exports placed in ../outputs/demo_assets/{fr_unique300,ablation4_shared300}. inputs.sha256 identifies the original files. A standalone recipient only needs the two CSVs. The public demo uses a separate DeepSeek Flash replay for its two illustrative clips. All 300-question comparisons use Qwen3-VL-Plus.
- No original videos, full query rationales, private server logs or credentials are bundled. Benchmark media and terms are available through https://huggingface.co/datasets/lmms-eval/Video-MME . Use the IDs in scores.csv to select the exact questions. Subject to availability and permissions, obtain originals from the benchmark.
- The project checkout at revision 6325f34 contains CFD_demo.ipynb, prompt/, modules/offline/cfd_ktv_offline.py, modules/online/cfd_asr_memory.py and modules/online/cfd_frame_router_unique.py. The public notebook defaults to DeepSeek Flash. Replaying an analysis does not regenerate the original hosted-model predictions. The historical frozen API launchers and caches are outside this package.

## Method notes

The visual index uses DINOv2-Large features, k-means++ with 10 initializations and random state 0. Local caption defaults include a 32,768 token context, presence penalty 1.5 and finite retries. The ASR engine was faster-whisper 1.2.1 with voice activity threshold 0.5 and word timestamps. Retrieval lowercases terms and drops one-character terms and stop words. BM25-style scoring uses k1 = 1.5 and b = 0.75. The model receives the newest selected event's segments first, then earlier selected events and finally globally ranked windows. The response contains an option, a confidence flag, time intervals and a rationale. Scores compare option letters only.

The scoring model assessed question and options at temperature zero. High tiers were assigned first by expansion priority, then low tiers by compression priority. The batch allocation balances one high tier with two low tiers. It does not require any visual pass. The archived method descriptions identify shared prefixes, so aggregation does not estimate independent service latency. The original shared evaluation plus the correction consumed 26,434,998 newly requested tokens in total, excluding offline model work.

## Links

[Interactive demo](https://cfd-watch-less-5051.middlecurl3.chatgpt.site) · [Course guide](https://nlp-course-cuhksz.github.io/writing-tips.html#tips)
