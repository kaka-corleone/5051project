import subprocess,json,time
from pathlib import Path
started=time.perf_counter()
with Path('/root/autodl-tmp/CFD/outputs/splitting/split_BV1bKA8ewEQF_20261126_211035.log').open("w") as log:
 result=subprocess.run(["/root/miniconda3/envs/transnet/bin/python","-u",
 "/root/autodl-tmp/CFD/cfd_split_pipeline.py",
 "/root/autodl-tmp/CFD/test/BV1bKA8ewEQF.mp4"],stdout=log,stderr=subprocess.STDOUT)
Path('/root/autodl-tmp/CFD/outputs/splitting/split_BV1bKA8ewEQF_20261126_211035.status.json').write_text(json.dumps({"exit_code":result.returncode,"elapsed_seconds":time.perf_counter()-started}))
