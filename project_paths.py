"""Project-relative source/import resolution. No model or API calls."""
from pathlib import Path
import json,os,sys
_ROOT=Path(__file__).resolve().parent
_MAP=json.loads((_ROOT/"module_paths.json").read_text())
def project_root():return _ROOT
def source_path(name):
 name=str(name)
 if name not in _MAP:raise KeyError("Unknown project module: "+name)
 return _ROOT/_MAP[name]
def project_join(base,name):
 # Redirect legacy source-file references only at the project root.
 # Model/data paths and temporary fixture roots retain normal pathlib behavior.
 if isinstance(name,str) and name in _MAP and Path(base).resolve()==_ROOT:
  return source_path(name)
 return base/name
def runtime_python():
 return Path(os.environ.get("CFD_RUNTIME_PYTHON",sys.executable))
def transnet_python():
 if os.environ.get("CFD_TRANSNET_PYTHON"):return Path(os.environ["CFD_TRANSNET_PYTHON"])
 base=runtime_python().parent.parent
 if base.parent.name=="envs":base=base.parent.parent
 return base/"envs/transnet/bin/python"
def bootstrap():
 paths=[str(_ROOT)]+[str((_ROOT/v).parent) for v in _MAP.values()]
 paths=list(dict.fromkeys(paths))
 for value in reversed(paths):
  if value not in sys.path:sys.path.insert(0,value)
 old=[v for v in os.environ.get("PYTHONPATH","").split(os.pathsep) if v]
 os.environ["PYTHONPATH"]=os.pathsep.join(list(dict.fromkeys(paths+old)))
 os.environ.setdefault("CFD_RUNTIME_PYTHON",str(sys.executable))
 return _ROOT
