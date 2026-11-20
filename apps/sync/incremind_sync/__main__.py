from pathlib import Path
import sys

repository = Path(__file__).resolve().parents[3]
sys.path[:1] = [str(repository / 'apps/sync'), str(repository / 'src')]

from incremind_sync.cli import main

raise SystemExit(main())
