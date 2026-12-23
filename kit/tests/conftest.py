import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MAMASHIELD_DB", str(Path(__file__).parent / "_test_visits.db"))
