import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_local_image_status_uses_storage_composition_without_audio_orchestration():
    path = ROOT / "src/backend/memory_app/local_image_provider.py"
    imports = [node.module for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig")))
               if isinstance(node, ast.ImportFrom)]
    assert "workspace_audio" not in imports
    assert "rebuild_storage" in imports


def test_local_image_provider_keeps_the_product_storage_authority():
    from backend.memory_app import local_image_provider, rebuild_storage

    assert local_image_provider.build_rebuild_object_store is rebuild_storage.build_rebuild_object_store
