from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tools import structure_audit as audit


@pytest.fixture
def source_root(monkeypatch, tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "SRC", source)
    return source


@pytest.mark.parametrize(
    ("size", "lines", "included"),
    [
        pytest.param(51201, 1, True, id="size-only"),
        pytest.param(2001, 1001, True, id="lines-only"),
        pytest.param(51201, 1001, True, id="both-exceeded"),
        pytest.param(51200, 1, False, id="exact-size-boundary"),
        pytest.param(1999, 1000, False, id="exact-line-boundary"),
        pytest.param(51200, 1000, False, id="both-exact-boundaries"),
        pytest.param(51200, 1001, True, id="size-boundary-lines-exceeded"),
        pytest.param(51201, 1000, True, id="line-boundary-size-exceeded"),
        pytest.param(10, 1, False, id="small-file"),
    ],
)
def test_large_files_include_either_strictly_exceeded_threshold(
    source_root, size, lines, included
):
    content = b"x\n" * (lines - 1) + b"x" * (size - 2 * (lines - 1))
    (source_root / "example.py").write_bytes(content)

    expected = [{"file": "src/example.py", "bytes": size, "lines": lines}]
    assert audit.scan_large_files() == (expected if included else [])


@pytest.mark.parametrize(
    "relative_path",
    [
        "example.txt",
        "node_modules/example.py",
        "frontend/node_modules/example.js",
        "dist/example.py",
        "frontend/dist/example.js",
    ],
)
def test_large_files_keep_suffix_and_generated_directory_exclusions(
    source_root, relative_path
):
    path = source_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x\n" * 60000)

    assert audit.scan_large_files() == []


@pytest.mark.parametrize("suffix", [".py", ".js", ".jsx", ".ts", ".tsx"])
def test_large_files_scan_each_supported_code_suffix(source_root, suffix):
    (source_root / f"example{suffix}").write_bytes(b"x" * 51201)

    assert audit.scan_large_files() == [
        {"file": f"src/example{suffix}", "bytes": 51201, "lines": 1}
    ]


@pytest.mark.parametrize(
    ("source", "module"),
    [
        ("from backend import api\n", "backend.api"),
        ("from ..api import job_runtime\n", "backend.api"),
        ("import os, backend.api.job_runtime\n", "backend.api.job_runtime"),
    ],
)
def test_reverse_imports_cover_each_import_form(source_root, source, module):
    path = source_root / "backend/memory_app/probe.py"
    path.parent.mkdir(parents=True)
    path.write_text(source, encoding="utf-8")

    assert audit.scan_reverse_imports() == [
        {"file": "src/backend/memory_app/probe.py", "line": 1, "module": module}
    ]


def test_reverse_imports_ignore_text_and_unrelated_packages(source_root):
    path = source_root / "backend/memory_app/probe.py"
    path.parent.mkdir(parents=True)
    path.write_text(
        '# from backend.api import job_runtime\n'
        'text = """\nimport backend.api.job_runtime\n"""\n'
        'import backend.apiculture, other.backend.api\n'
        'from backend import apiculture\n'
        'from . import api\n',
        encoding="utf-8",
    )

    assert audit.scan_reverse_imports() == []


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_measure_counts_legacy_frontend_calls_except_companion_and_tests(source_root):
    _write(
        source_root / "frontend/src/features/library/api.js",
        "fetch('/api/rebuild/library/x'); fetch(`/api/recognition/settings`); fetch('/api/v2/library')\n",
    )
    _write(source_root / "frontend/src/features/companion/api.js", "fetch('/api/rebuild/companion/chat')\n")
    _write(source_root / "frontend/src/features/library/api.test.js", "fetch('/api/rebuild/library/x')\n")
    _write(source_root / "frontend/src/shared/workspace.js", "const base = '/api/workspace/v1/items'\n")
    _write(source_root / "frontend/src/shared/other.js", "const name = '/api/rebuilder'\n")

    metrics = audit.measure_structure()

    assert metrics["frontend_legacy_refs"] == 3
    assert metrics["frontend_legacy_files"] == 2


def test_measure_counts_literal_policy_pins_outside_policies_only(source_root):
    _write(
        source_root / "backend/memory_app/v2/reader.py",
        "get('retrieve', version='@3')\nget('scope', version=selected)\nget(\"rank\", version=\"2\")\n",
    )
    _write(source_root / "backend/memory_app/v2/policies/inner.py", "get('retrieve', version='@1')\n")

    metrics = audit.measure_structure()

    assert metrics["literal_policy_pins"] == 2
    assert metrics["v2_top_level_modules"] == 1


def test_measure_counts_routes_oversized_sources_rebuild_files_and_documents(source_root, tmp_path):
    _write(source_root / "backend/api/routes/old.py", "@router.get('/a')\ndef a(): pass\n@router.post('/b')\ndef b(): pass\n")
    _write(source_root / "backend/memory_app/v2/new.py", "@router.get('/c')\ndef c(): pass\n")
    _write(source_root / "backend/big.py", "x\n" * 1500)
    _write(source_root / "backend/edge.py", "x\n" * 1499)
    _write(source_root / "frontend/src/features/rebuild/a.js", "export {}\n")
    _write(source_root / "frontend/src/features/rebuild/b.jsx", "export {}\n")
    _write(tmp_path / "AGENTS.md", "0123456789")

    metrics = audit.measure_structure()

    assert metrics["legacy_routes"] == 2
    assert metrics["files_over_1500_lines"] == 1
    assert metrics["rebuild_feature_files"] == 2
    assert metrics["doc_bytes:AGENTS.md"] == 10
    assert metrics["doc_bytes:notes/task.md"] == 0


def test_lowered_limits_only_lower_ratchets_and_keep_document_caps():
    limits = {"legacy_routes": 10, "doc_bytes:AGENTS.md": 500, "rebuild_feature_files": 3}
    measured = {"legacy_routes": 7, "doc_bytes:AGENTS.md": 200, "rebuild_feature_files": 5, "literal_policy_pins": 4}

    assert audit.lowered_limits(measured, limits) == {
        "doc_bytes:AGENTS.md": 500,
        "legacy_routes": 7,
        "literal_policy_pins": 4,
        "rebuild_feature_files": 3,
    }
    assert audit.compare_budget(measured, limits) == {
        "missing": ["literal_policy_pins"],
        "stale": [],
        "exceeded": {"rebuild_feature_files": {"measured": 5, "limit": 3}},
    }


def test_lower_budget_cli_writes_stable_lf_in_an_isolated_repository(tmp_path):
    repository = Path(audit.__file__).resolve().parents[1]
    tools = tmp_path / 'tools'
    tools.mkdir()
    (tmp_path / 'src').mkdir()
    for name in ('__init__.py', 'structure_audit.py', 'python_imports.py'):
        shutil.copy2(repository / 'tools' / name, tools / name)
    original = json.loads((repository / 'tools/structure_budget.json').read_text(encoding='utf-8'))
    original['limits'] = {name: 1_000_000 if name.startswith('doc_bytes:') else 100
        for name in original['limits']}
    budget = tools / 'structure_budget.json'
    budget.write_text(json.dumps(original, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')

    command = [sys.executable, str(tools / 'structure_audit.py'), '--lower-budget']
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', check=True)
    assert all(value == 0 for value in json.loads(result.stdout)['measured'].values())
    written = budget.read_bytes()
    assert b'\r\n' not in written
    assert json.loads(written)['limits'] == {name: 1_000_000 if name.startswith('doc_bytes:') else 0
        for name in original['limits']}
    subprocess.run(command, cwd=tmp_path, capture_output=True, check=True)
    assert budget.read_bytes() == written


def test_reverse_imports_report_actual_lines_and_package_relative_imports(source_root):
    path = source_root / "backend/memory_app/__init__.py"
    path.parent.mkdir(parents=True)
    path.write_text(
        '\n\nfrom ..api import job_runtime\n'
        'def deferred():\n    from backend.api.models import Model\n',
        encoding="utf-8",
    )

    assert audit.scan_reverse_imports() == [
        {"file": "src/backend/memory_app/__init__.py", "line": 3, "module": "backend.api"},
        {
            "file": "src/backend/memory_app/__init__.py",
            "line": 5,
            "module": "backend.api.models",
        },
    ]
