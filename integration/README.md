# Feature snapshots: temporary integration boundary

This directory must exist for the read-only Docker mount.
The actual file `feature_snapshots.json` is not included or fabricated.
Semyon's real `features.build_features(tables)` must produce the features.
Until its source and table schemas can be inspected, the backend accepts an
explicit server-managed snapshot instead of guessing column names or formulas.

File format: a JSON array. Each record has:

- `inn`: string;
- `product_id`: backend's technical product ID;
- `amount`: decimal string matching the requested amount;
- `term_months`: integer matching the requested term;
- `features`: exactly all ten keys listed in `backend/app/scoring.py`.

Values are finite numbers or null. Missing model features are rejected.
Only use synthetic data. Mount snapshots read-only. The client cannot upload
or override them. There must be exactly one matching record. Changing the
amount or term requires recalculating features, including PTI.

This is for a fixed hackathon demonstration, not fresh company evaluation.
The recommended next integration replaces this snapshot lookup with a provider
that reads synthetic CSV tables and calls `features.build_features` for the
current request. Keep model invocation and snapshot persistence unchanged.
