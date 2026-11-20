from backend.shared.backup import (
    backup_database,
    backup_runtime,
    fingerprint_runtime_restore_source,
    main,
    prune_automatic_backups,
    read_backup_catalog,
    restore_runtime,
    runtime_backup_exclusions,
    runtime_backup_roots,
    verification_metadata,
    verify_runtime_backup,
    write_backup_catalog,
)


if __name__ == "__main__":
    main()
