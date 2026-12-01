# Centralized Configuration & Global Dataset Manager

Only use on traffic and data you are permitted to collect. No direct API requests or changes to interception. Existing access/auth/rate limit stops remain. Back up the current source files, copy this release into the existing project, leave `data/` intact. `patch_collector.py` is not needed. Python 3.10+.

## Install and test

```powershell
python -m pip install PyYAML
python -m unittest -v test_checkpoint test_dataset_manager
```

Existing uiautomator2 and HTTP Toolkit setup stays the same. `config.yaml` paths are relative to the YAML file. Only implemented options are allowed. Minimum review count is still 200 in `review_pagination.py`; host/port are still 127.0.0.1:8765. One category per run; no multi-location control yet. CLI overrides YAML for new runs. Old CLI without `--config` or `--dataset-db` still works without global sync.

## Import older CSVs (optional, local only)
Adjust the two input paths to where your legacy CSVs actually live. Defaults for global database and export match the included config.

```powershell
python dataset_manager.py import-csv --restaurants "data/processed/restaurants.csv" --reviews "data/processed/reviews.csv"
python dataset_manager.py sync-run "data/run_20261130_164007_625276"
```

To import every compatible checkpoint from a folder:

```powershell
python dataset_manager.py sync-all data
```

This reads only committed COMPLETED results, even if per-run CSV export did not finish. Repeating import or sync does not create duplicate IDs. It will not automatically search/import unrelated files. If using custom storage paths, supply `--db` and `--out` before the subcommand (paths must match YAML). Existing input CSV files are not overwritten by import with default output paths; the CLI also refuses overlapping input/output paths.

## Start a small authorized test run

```powershell
python collector_mvp.py --config config.yaml --restaurants 1 --max-reviews 200
```

After verifying the actual run, `python collector_mvp.py --config config.yaml` uses the existing defaults (50 shops, 300 reviews). Do not expand beyond your authorization. Global sync happens at startup (repair missing sync), after a completed restaurant commit and at shutdown. Global database stores all unique observations, not capped per shop across runs. Per-run hard cap is unchanged.

Global skip occurs after verified Detail: metadata and at least max_reviews unique **nonempty** review texts already in global DB. It does not count toward the target of new completed restaurants. Otherwise existing review pagination collects a fresh sample; no exact incremental top-up yet. Skip is based on text presence, not aspect relevance or absence of spam. Skipped/partial run results are not synced. Checkpoint remains authoritative; DBs are separate transactions, repeat sync repairs interruption between commits. If discovery limits are reached, a run can end with fewer new restaurants than requested.

## Resume

```powershell
python collector_mvp.py --resume "data/run_YYYYMMDD_HHMMSS_xxxxxx"
```

Do not pass `--config` on resume. Saved parameters and global storage paths are restored. Old checkpoints are compatible, but without saved global storage they must be merged using `sync-run`. If access is denied or rate limited, stop for manual review; do not resume to bypass restrictions. Keep the same approved app location. If local storage location changes, use standalone sync commands rather than editing checkpoint manually. Run one collector at a time.

## Global output / inspection

```powershell
python dataset_manager.py export
python dataset_manager.py count 1168809
```

- `data/dataset.sqlite3`: restaurants (PK restaurant_id), reviews (PK restaurant_id + review_id), provenance (origin path, original source_file, timestamp) and dataset_meta.
- `data/global_processed/restaurants.csv`, `reviews.csv`, `orphan_reviews.csv`, `stats.json`.
- Reviews without restaurant metadata are retained in DB and orphan CSV; they automatically appear in main review CSV when corresponding metadata arrives. Empty review text is retained but excluded from skip count. Phone/email patterns are masked on import, not guaranteed complete de-identification. Spam/relevance not filtered here.
- Latest collected_at wins using UTC-normalized timestamps; if equal, first stored version wins. Original timestamp and source_file preserved; provenance retains source references, not all historical payload versions. The current row can be replaced even if newer values are blank. No deletion of old rows on re-import. CSV import transaction rolls back on malformed row.
- Global export is serialized and reads one database snapshot; files are individually replaced, not all atomically together. Re-export if interrupted. Local database and data files should not be publicly committed to Git.

## Validation and scope
11 unit tests (5 checkpoint, 6 new). Legacy CSV import tested twice against the supplied 208 restaurant and 35,867 review rows, no duplicated keys after repeat. 566 orphan reviews, 626 empty texts (all records), 35,301 review rows in main export. Emulator and Windows runtime not tested here. Existing low-count checkpoint classification remains conservative for non-contiguous pages; no new page-continuity requirement for reaching target. No user data bundled in ZIP.
