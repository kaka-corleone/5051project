CFD KTV batch runner

Current frozen settings are copied from the completed EuBhksmj0sQ run.
No benchmark is started during installation/validation.

Notebook - launch all remaining five videos:
import sys, importlib
sys.path.insert(0, "/root/autodl-tmp/CFD")
import cfd_batch_ktv
importlib.reload(cfd_batch_ktv)
job = cfd_batch_ktv.launch(_deepseek_key)

If the notebook does not contain _deepseek_key:
from getpass import getpass
_deepseek_key = getpass("DeepSeek API Key: ")

Notebook - status:
cfd_batch_ktv.status()

Notebook - resume the latest batch (not a new batch):
job = cfd_batch_ktv.launch(_deepseek_key, resume=True)

Optional: launch only one video:
job = cfd_batch_ktv.launch(_deepseek_key, video_ids=["Cb91B0wZYLE"])

Terminal alternative:
cd /root/autodl-tmp/CFD
/root/miniconda3/bin/python cfd_batch_ktv.py run
# Enter API key privately at the getpass prompt. The worker detaches.
/root/miniconda3/bin/python cfd_batch_ktv.py status
/root/miniconda3/bin/python cfd_batch_ktv.py resume

Read current log in a terminal:
OUT=$(/root/miniconda3/bin/python -c 'import json; print(json.load(open("/root/autodl-tmp/CFD/outputs/videomme/latest_batch_ktv_job.json"))["output_dir"])')
tail -f "$OUT/batch.log"
# Ctrl+C exits tail only; the batch continues.

Outputs:
outputs/videomme/batch_ktv_<timestamp>/batch.log
outputs/videomme/batch_ktv_<timestamp>/batch_summary.json
outputs/videomme/batch_ktv_<timestamp>/batch_summary.csv
Per video: videos/<videoID>/report.json, stage_times.csv,
retry_details.csv, question_results.csv, combined_evaluation.json.
Original offline and QA attempt directories include raw captions,
request diagnostics, token usage, stage timing and 1-second GPU samples.

Resume behavior:
Completed videos and saved question records are skipped.
An incomplete offline run resumes if feature/selection caches are complete;
otherwise a new offline attempt is created, preserving the old attempt.
An orphaned subprocess must finish before resuming the batch.
Each failed video is marked and the next video is attempted.

Accounting:
Keys are passed only via private process environment, never written to reports.
Retry table distinguishes token-limit failures and transport failures.
Token-limit termination alone is not a semantic proof of repetition;
raw failed text is preserved under _diagnostics for inspection.
Saved monitor reports from resumed attempts are summed once each.
A forcibly killed process may lack final timing/usage; this cannot be
reported as zero cost. Raw logs and GPU samples remain available.
GPU memory is sampled whole-device GiB; cloud GPU is not observable.
Correct option matches with Confidence=false are separately reported.
