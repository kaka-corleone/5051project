from pathlib import Path
import subprocess,json,time
start=time.perf_counter()
with Path('/root/autodl-tmp/CFD/outputs/offline_pipeline/throne_sampling_1795966418871400615.log').open("w") as out:
 result=subprocess.run(["/root/miniconda3/bin/python","-u","/root/autodl-tmp/CFD/cfd_offline_pipeline.py","/root/autodl-tmp/CFD/movie/samples/throne_of_blood_30min.mp4","--max-event-seconds","120"],stdout=out,stderr=subprocess.STDOUT)
Path('/root/autodl-tmp/CFD/outputs/offline_pipeline/throne_sampling_1795966418871400615.status.json').write_text(json.dumps({"exit_code":result.returncode,"elapsed_seconds":time.perf_counter()-start}))
