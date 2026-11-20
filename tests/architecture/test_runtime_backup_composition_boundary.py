import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_legacy_snapshots_use_shared_recovery_and_the_composed_preview():
    path = ROOT / "src/backend/api/routes/product/vault_snapshots.py"
    imports = [node.module for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig")))
               if isinstance(node, ast.ImportFrom)]
    assert "backend.shared.backup" in imports
    assert "backend.shared.runtime_recovery" in imports
    assert not any(module in imports for module in (
        "backend.memory_app.backup", "backend.memory_app.runtime_recovery",
        "backend.memory_app.runtime_restore_preview",
    ))


def test_recovery_cli_imports_the_implemented_shared_operations():
    source = (ROOT / 'src/backend/vault_recovery_cli.py').read_text(encoding='utf-8')
    modules = {node.module for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)}
    assert 'backend.shared.runtime_recovery' in modules
    assert 'backend.memory_app.runtime_recovery' not in modules


def test_product_backup_entries_reuse_shared_operations():
    from backend.memory_app import backup as product_backup, runtime_recovery as product_recovery
    from backend.shared import backup, runtime_recovery

    for name in ("backup_database", "runtime_backup_exclusions", "fingerprint_runtime_restore_source",
                 "backup_runtime", "restore_runtime", "runtime_backup_roots", "main"):
        assert getattr(product_backup, name) is getattr(backup, name)
    for name in ("RuntimeRestoreArchiveInvalid", "RuntimeRecoveryOperation",
                 "load_runtime_recovery_operation", "build_restore_plan", "prepare_runtime_recovery",
                 "adopt_prepared_runtime", "queue_runtime_recovery", "runtime_recovery_summary"):
        assert getattr(product_recovery, name) is getattr(runtime_recovery, name)


def test_every_daily_jobs_entry_composes_the_product_preview_factory():
    from fastapi import FastAPI
    from backend.memory_app.runtime_restore_preview import RuntimeRestorePreviews
    from backend.memory_app.v2.daily import install_daily_jobs

    application = FastAPI()
    jobs = install_daily_jobs(application)
    assert application.state.memory_daily_jobs is jobs
    assert application.state.runtime_restore_preview_factory is RuntimeRestorePreviews
