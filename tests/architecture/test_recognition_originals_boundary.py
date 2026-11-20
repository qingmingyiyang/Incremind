import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_recognition_original_authority_has_no_product_imports():
    violations = []
    for path in (ROOT / "src/backend/recognition").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("backend.memory_app"):
                violations.append((path.name, node.lineno, node.module))
    assert violations == []


def test_product_originals_compatibility_reuses_the_domain_authority():
    from backend.memory_app import original_sources as compatibility
    from backend.recognition import original_sources as domain

    names = (
        "ORIGINAL_TYPES", "CONVERSATION_ARCHIVES", "TurnMaterialRevisionConflict",
        "conversation_archive_item", "is_conversation_archive", "original_content_identity",
        "original", "alias", "resolve", "all_originals",
        "source_store",
    )
    for name in names:
        assert getattr(compatibility, name) is getattr(domain, name)


def test_material_resolution_keeps_filed_documents_in_product_composition():
    from backend.memory_app import original_sources as compatibility
    from backend.recognition import original_sources as domain
    from backend.recognition import product_draft_dependencies

    assert compatibility.resolve_turn_material.__module__ == compatibility.__name__
    assert compatibility.document_roots is product_draft_dependencies.document_roots
    assert not hasattr(domain, "resolve_turn_material")
    assert not hasattr(domain, "document_roots")
    tree = ast.parse((ROOT / "src/backend/recognition/original_sources.py").read_text(encoding="utf-8-sig"))
    assert all(node.module != "backend.recognition.document_filings"
               for node in ast.walk(tree) if isinstance(node, ast.ImportFrom))


def test_recognition_primitives_keep_the_existing_public_identities():
    from backend import recognition
    from backend.recognition import contracts, service

    for name in ("RecognitionError", "RecognitionConflict", "WorkScope"):
        assert getattr(recognition, name) is getattr(service, name) is getattr(contracts, name)
    assert contracts.WorkScope("local-user", "alpha").key == "local-user~alpha"
