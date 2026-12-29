"""`-t .` 없이 `discover -s tests` 로 돌릴 때의 `from tests import *` 자리. 패키지로 돌리면 쓰이지 않는다."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
