from __future__ import annotations
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("THERMCAP_DB", tempfile.mkstemp(suffix=".db")[1])


@pytest.fixture()
def client():
    """每个夹具一张全新库：先定新路径，再建表播种，保证重启/落点可重复。"""
    from app import db as dbmod
    from app.seed import seed_if_empty
    from fastapi.testclient import TestClient
    from app.main import app

    fresh = Path(tempfile.mkstemp(suffix=".db")[1])
    fresh.unlink(missing_ok=True)
    dbmod.DB_PATH = fresh
    seed_if_empty()

    with TestClient(app) as c:
        yield c
