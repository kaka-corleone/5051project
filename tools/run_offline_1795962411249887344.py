from pathlib import Path
import subprocess,json,time
start=time.perf_counter()
with Path('/root/autodl-tmp/CFD/outputs/offline_pipeline/offline_1795962411249887344.log').open("w") as out:
 p=subprocess.run(["/root/miniconda3/bin/python","-u","/root/autodl-tmp/CFD/cfd_offline_pipeline.py","/root/autodl-tmp/CFD/test/test4(10min).mp4","--max-event-seconds","120"],stdout=out,stderr=subprocess.STDOUT)
Path('/root/autodl-tmp/CFD/outputs/offline_pipeline/offline_1795962411249887344.status.json').write_text(json.dumps({"exit_code":p.returncode,"elapsed_seconds":time.perf_counter()-start}))
