#!/usr/bin/env python3
"""Create or validate the TLS material of Airflow's metadata database (``airflow-postgres``).

The audit export login ``airflow_audit_reader`` (the StarRocks catalog ``airflow_audit``) may
only connect over TLS and verify the server (intent 20261130-airflow-audit-exposure, AR-6 to
AR-8). Airflow's own connections are unchanged. The logic is shared in ``postgres_tls.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import postgres_tls  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(postgres_tls.main(postgres_tls.AIRFLOW_DB))
