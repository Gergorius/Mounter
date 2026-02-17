
from contextvars import *
from pathlib import Path

OBJECT_PATH = ContextVar("OBJECT_PATH", default=Path("obj"))