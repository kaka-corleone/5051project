"""Unified project CLI. python run.py --list | test | <module_name> [arguments]."""
import sys,runpy,unittest,json
from project_paths import bootstrap,source_path,project_root
bootstrap()
if __name__=="__main__":
 args=sys.argv[1:]
 if not args or args[0]=="--list":
  print("\n".join(sorted(json.loads((project_root()/"module_paths.json").read_text()))))
 elif args[0]=="test":
  suite=unittest.defaultTestLoader.discover(str(project_root()/"modules/checks"),pattern="test_*.py")
  result=unittest.TextTestRunner(verbosity=1).run(suite)
  raise SystemExit(0 if result.wasSuccessful() else 1)
 else:
  name=args[0] if args[0].endswith(".py") else args[0]+".py"
  target=source_path(name);sys.argv=[str(target)]+args[1:]
  runpy.run_path(str(target),run_name="__main__")
