# Multi-location pilot

Based on the latest source uploaded by the user. Use only on authorized test traffic. No request replay, query rewriting, or access-limit retries. Back up the existing source/config and retain data/. This archive deliberately does not overwrite config.yaml.

## Run

Install existing dependencies `python -m pip install uiautomator2 PyYAML`.

```powershell
python -m unittest -v test_checkpoint test_dataset_manager test_task_manager test_location
python task_manager.py --config config.location.example.yaml --location loc_001 --category "Trà Sữa" --dry-run
python task_manager.py --config config.location.example.yaml --location loc_001 --category "Trà Sữa"
```

Use the example only after confirming its storage paths match your existing dataset. Alternatively add the `location` section from the example to your current config.yaml and use that file. Without an enabled location section the original category-only flow remains available. `--location` can be repeated; selected anchors run in YAML order, then categories in configured order. The example uses a one-restaurant pilot (200 reviews), not the previous large defaults. Do not run a full batch until permission and location behavior are confirmed.

Resume: `python task_manager.py --resume "data/batches/<actual_batch_folder>"`. Location settings are frozen in the manifest and checkpoint. Old manifests without anchors keep their original behavior. On a resumed collection the first unfinished task reapplies the GPS/address; a completed checkpoint can sync without opening the app.

## Location logic

ADB geo fix (longitude before latitude), return to Home, open delivery address, map icon, current-location icon, wait at least 5 s and two matching suggestion snapshots, select the first suggestion, confirm Home. The unlabeled icon selectors use structural and relative-bound guards derived from the two uploaded XMLs and the earlier Home XML. Unexpected screens or ambiguous elements stop. Unchanged suggestions are possible and do not prove freshness. Every subsequent Detail pair must contain one valid latitude/longitude pair within the configured tolerance of the anchor before reviews are collected. This validates observed request coordinates, not independently the server's location semantics or the exact delivery-address geocode. The selected POI may be offset; inspect the app and request rather than automatically widening tolerance. No headers, full URLs or other query parameters are saved. Same-anchor tasks retain the user's existing Back/restart navigation behavior. A location change uses Back up to 3 times (one restart if Home navigation fails); failure to select address or open category at a new anchor stops instead of retrying the location workflow.

## Output

Per-task config and `report.json` record anchor and verified request evidence. Global SQLite adds `collection_context` and exports `collection_context.csv` for committed restaurants, without changing store coordinates or existing CSV schemas. Existing data are not retroactively tagged, and globally skipped restaurants are not recorded in this table. Repeat sync is idempotent. The Global DB and prior checkpoints are retained. Request coordinates are logged only in enabled anchor tasks.

## Tests / limitations

25 unit tests passed offline (19 existing + 6 new). Selectors also checked against original home.xml, category(1).xml, location(1).xml, select_location(1).xml. Tests use synthetic UI and simulated ADB/child processes; no live emulator or HTTP Toolkit verification. The first suggestion can be stale even after 5s; the request gate is the available independent check, and cannot guarantee server-side delivery semantics. No automatic permission bypass, retries on HTTP 401/403/429, or changes to HTTP Toolkit rules. No test on Windows process locking. Keep the emulator exclusively for this collector during the pilot.
