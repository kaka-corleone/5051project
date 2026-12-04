import subprocess,json,time
from pathlib import Path
started=time.perf_counter()
with Path('/root/autodl-tmp/CFD/outputs/captioning/caption_clips_test4_20261126_212646.log').open("w") as output:
 result=subprocess.run(["/root/miniconda3/bin/python","-u",
 "/root/autodl-tmp/CFD/cfd_caption_clips.py",
 "/root/autodl-tmp/CFD/test/test4(10min).mp4"],stdout=output,stderr=subprocess.STDOUT)
Path('/root/autodl-tmp/CFD/outputs/captioning/caption_clips_test4_20261126_212646.status.json').write_text(json.dumps({"exit_code":result.returncode,"elapsed_seconds":time.perf_counter()-started}))
