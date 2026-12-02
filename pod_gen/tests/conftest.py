import pytest


@pytest.fixture(autouse=True)
def _datos_en_tmp(tmp_path, monkeypatch):
    """Los tests nunca escriben en la carpeta de datos real (C:\\pod_gen-data)."""
    monkeypatch.setenv("POD_GEN_DATA_DIR", str(tmp_path))
