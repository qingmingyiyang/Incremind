import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_credential_capture_uses_the_shared_asr_authority():
    path = ROOT / "src/backend/api/routes/credential_capture.py"
    imports = [node.module for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig")))
               if isinstance(node, ast.ImportFrom)]
    assert "backend.shared.asr_credentials" in imports
    assert "backend.memory_app.asr_credentials" not in imports


def test_product_asr_credential_entry_keeps_the_shared_owners():
    from backend.memory_app import asr_credentials as product
    from backend.shared import asr_credentials as shared

    for name in ("AsrCredentialError", "asr_credential_authority", "store_asr_credential"):
        assert getattr(product, name) is getattr(shared, name)
