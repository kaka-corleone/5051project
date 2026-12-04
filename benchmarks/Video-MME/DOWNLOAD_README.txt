Video-MME long-video pilot subset

Source repository: https://huggingface.co/datasets/lmms-eval/Video-MME
Download transport: https://hf-mirror.com/datasets/lmms-eval/Video-MME
Selection: 10 long videos, fixed seed 20261201, independent of answer content.
This subset is a pipeline pilot, not the full benchmark score.

videos/: verified original MP4 files (ZIP CRC32 and ffprobe checked).
long10_manifest.json: reproducible selected video/archive member list.
long10_questions.json: 30 questions without answer fields.
long10_answers.json: reference answers for scoring only.
long10_annotations.json: original selected annotations, including answers.
annotations.json: all 2700 original question annotations.
subtitle.zip: provided subtitles, not to be supplied in the no-subtitle evaluation setting.
download_status.json: current progress and verified-video metadata.
download_long10.log: download log.

Resume after interruption:
cd /root/autodl-tmp/CFD/benchmarks/Video-MME
/root/miniconda3/bin/python -u download_long10.py
Do not launch concurrently with an existing download worker.

Video bytes are extracted by exact HTTP ranges from original ZIP archive members, without re-encoding.
Only a uniquely validated Range response is accepted, and partial downloads are retained for resuming.
No model inference is performed by this downloader.
