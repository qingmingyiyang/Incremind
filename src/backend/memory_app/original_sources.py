from backend.recognition import RecognitionConflict
from backend.recognition.original_sources import (
    CONVERSATION_ARCHIVES,
    ORIGINAL_TYPES,
    TurnMaterialRevisionConflict,
    alias,
    all_originals,
    conversation_archive_item,
    is_conversation_archive,
    original,
    original_content_identity,
    resolve,
    source_store,
)
from backend.recognition.product_draft_dependencies import document_roots


def resolve_turn_material(records, scope, item):
    """Resolve a material identity and its L0 closure through existing stores."""
    from copy import deepcopy
    if set(item) != {"type", "id", "revision", "project_id"}:
        raise RecognitionConflict("turn material must identify exactly one authoritative object")
    kind, identity = item["type"], item["id"]
    if item["project_id"] != scope.project_id or type(item["revision"]) is not int:
        raise RecognitionConflict("turn material identity is invalid")
    if kind in {"original_item", "original_source"}:
        row = original(records, scope, kind, identity)
        roots = [{"type": kind, "id": identity, "revision": row.revision}]
        ref_kind, collection = "source", "workspace" if kind == "original_item" else "sources"
    elif kind in {"document", "recognition", "experience"}:
        collection = {"document": "documents", "recognition": "recognitions", "experience": "recognition_experiences"}[kind]
        row = records.read(collection, identity)
        if row is None:
            raise RecognitionConflict("turn material is unavailable")
        project = row.payload.get("project_id") if kind == "document" else row.payload.get("scope", {}).get("project_id")
        if project != scope.project_id:
            raise RecognitionConflict("turn material is outside the requested scope")
        if kind == "document":
            from backend.recognition.document_filings import filing_experience, DocumentFilingError
            try:
                copied = filing_experience(records, scope, identity)
            except DocumentFilingError as error:
                raise RecognitionConflict(str(error)) from error
            roots = ([{'type': 'experience', 'id': copied.object_id, 'revision': copied.revision}]
                if copied is not None else [{"type": root_type, "id": root_id, "revision": revision}
                    for root_type, root_id, revision in document_roots(records, scope, row.payload.get("source_refs", []))])
            if not roots:
                raise RecognitionConflict("turn document has no original authority")
        else:
            roots = [{"type": kind, "id": identity, "revision": row.revision}]
        ref_kind = "document" if kind == "document" else "atom"
    else:
        raise RecognitionConflict("turn material type is invalid")
    if row.revision != item["revision"]:
        raise TurnMaterialRevisionConflict("turn material revision conflicted")
    return {**deepcopy(item), "payload": deepcopy(dict(row.payload)),
            "ref": {"kind": ref_kind, "object_id": identity, "uri": f"crp://default/{collection}/{identity}"}}, roots
