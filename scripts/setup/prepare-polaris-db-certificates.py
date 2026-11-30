#!/usr/bin/env python3
"""Create or validate the TLS material of Polaris's database (``polaris-db``).

The audit export logins (the StarRocks catalog ``polaris_audit`` and the purge service) may
only connect over TLS and verify the server (intent 20261126-polaris-audit-capture, BR-6 to
BR-8). The logic is shared with Airflow's database in ``postgres_tls.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import postgres_tls  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(postgres_tls.main(postgres_tls.POLARIS_DB))
