# Multi-category collection

Use only on traffic and data you are authorized to collect. No new API calls, request replay, or interception changes. Back up the current source and YAML, copy this release into the project, keep `data/` intact. This release is based on the previous Global Dataset ZIP, not unseen local edits. Python 3.10+; keep your existing Android/HTTP Toolkit setup. Install PyYAML if needed.

```powershell
python -m pip install PyYAML
python -m unittest -v test_checkpoint test_dataset_manager test_task_manager
```

## Configure and run

`config.yaml` now supports `collection.categories`, a list of exact UI labels. The sample has Trà Sữa, Bún, Mì, Phở (one label), and Cơm; all were visible in a supplied Home XML. Only Trà Sữa has a previously reported end-to-end run; other categories need live verification. Paths resolve relative to the YAML file. Keep the approved app location unchanged; no automatic GPS switching. Existing minimum 200 review count and per-task limits remain. `--restaurants` is the target of newly completed restaurants per task, not the whole batch. Global skips do not count toward that target. The default config preserves 50 per task and 300 reviews; start with a small authorized pilot, not the defaults.

```powershell
python task_manager.py --config config.yaml --restaurants 1 --max-reviews 200 --dry-run
python task_manager.py --config config.yaml --restaurants 1 --max-reviews 200 --category "Trà Sữa" --category "Cơm"
```

Omit `--category` to select all configured categories. Repeat it to select a subset in the desired order. Dry run does not create data, start the app or connect to the network. CLI overrides are saved in the batch manifest. Use either `collection.category` or `collection.categories`, not both. The old single-run CLI remains supported with an old YAML or a YAML with only one category; multi-category YAML is deliberately rejected by `collector_mvp.py --config` to prevent silently running just the first category. Batch manager invokes the existing collector with a prepared task checkpoint and `--resume`. Do not run two collectors against the same emulator/receiver.

## Resume and status

The `[BATCH]` log prints the actual directory. Substitute it below:

```powershell
python task_manager.py --status "data/batches/batch_YYYYMMDD_HHMMSS_xxxxxx"
python task_manager.py --resume "data/batches/batch_YYYYMMDD_HHMMSS_xxxxxx"
```

Resume reads the saved manifest, not current YAML. The task that is incomplete is processed again from its own restaurant-level checkpoint. Successfully committed and synced tasks are skipped. A task that committed its target but failed during sync/export is rerun in offline completed-checkpoint mode to repair sync, without opening the app. Any nonzero child exit or incomplete target (including discovery limits with exit 0) stops the entire batch. After an access/auth/rate-limit stop, do not resume to bypass restrictions. Inspect the cause; resume only when authorized and resolved. After Ctrl+C verify the child exited before resuming. Batch locks serialize supervisors using the same global DB; the collector's own run lock and port binding also remain. No automatic retries. If a checkpoint is corrupt, stop for manual inspection rather than silently recreating it.

```
data/
  dataset.sqlite3
  global_processed/
  batches/batch_.../
    manifest.json             # frozen task config
    status.json               # latest snapshot after a task stops
    tasks/001/
      checkpoint.sqlite3
      attempts/
      processed/
      task_done.json           # created only after target + child success
    tasks/002/
```

Global Dataset commands remain unchanged: see README_global.md for import, export, sync-all, and deduplication. A completed task is not repeated if the global DB is manually deleted; use `dataset_manager.py sync-all data` to recover it from checkpoints (and import legacy CSVs again if needed). `--status` computes status from checkpoints, not only the saved status.json. It does not start the app. Global dataset storage is common across all tasks. Incomplete task results are not committed. Existing global skip checks nonempty review texts, not relevance; exact incremental top-up and cross-task category membership are not implemented.

## Changes / tests

New `task_manager.py`, `test_task_manager.py`; updated `config_loader.py`, `config.yaml`, `checkpoint.py`, `test_checkpoint.py`, and this README. Collector, parser, dataset manager and UI modules unchanged. Low-count end-of-data classification no longer requires consecutive page numbers: explicit `has_more=False` and `pending_next_page=False` are required for SKIPPED when below minimum. Otherwise PARTIAL. Other stop rules unchanged. 19 unit tests, including real offline subprocess sync on already-completed checkpoints and simulated pause/resume. No live Emulator test of category switching, Windows process/locking behavior or new categories in this release. No user data included. See README_global.md and README_checkpoint.md for historical documentation; use this README for the new launch commands.
