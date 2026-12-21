"""Entry point of one DAG task inside the pinned OpenMetadata ingestion image (C3; BR-8.3).

    python -m lakehouse_openmetadata <task> [--environment prod|uat]

Tasks: starrocks_metadata, starrocks_lineage, starrocks_samples, starrocks_profiler (per
environment), metabase, airflow, access, lineage. The sampler and the profiler read only the
tables that may have changed since their latest profile (freshness.py, BR-2.6). Exit 0: done; 3: skipped (the reason is the last log line); anything
else: failed. Configurations are built in memory from the product files and the secret files
mounted for this task (BR-2.1, BR-10.1); nothing is written to disk.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .workflows import describe, run_workflows

EXIT_DONE, EXIT_FAILED, EXIT_SKIP = 0, 1, 3
SECRETS_DIR = Path(os.environ.get("LAKEHOUSE_OM_SECRETS", "/run/secrets/openmetadata"))
PRODUCTS_DIR = Path(os.environ.get("LAKEHOUSE_DATA_PRODUCTS_DIR", "/opt/lakehouse/data-products"))
TASKS = ("starrocks_metadata", "starrocks_lineage", "starrocks_profiler", "starrocks_samples", "metabase", "airflow", "access", "lineage", "grants", "agents")
ENVIRONMENT_TASKS = {"starrocks_metadata", "starrocks_lineage", "starrocks_profiler", "starrocks_samples"}
VALUE_MODES = {"profiler", "samples"}
LOGGER = logging.getLogger("lakehouse_openmetadata")


class Skip(Exception):
    """The task has nothing to do now (for example Metabase isn't running)."""


def secret(name: str) -> str:
    path = SECRETS_DIR / name
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        raise RuntimeError(f"secret file {name} is not mounted for this task") from None
    if not value:
        raise RuntimeError(f"secret file {name} is empty")
    return value


def load_products():
    import data_products  # mounted read-only next to the package

    return [p for p in data_products.load_all(PRODUCTS_DIR)]


def reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        return False


def changed_tables(products, environment: str, secrets, endpoints) -> dict[str, list[str]]:
    """Catalog -> the FQNs the profiler and the sampler read this run (BR-2.6)."""
    import pymysql  # in the ingestion image (StarRocks connector)

    from . import configs
    from .freshness import tables_to_profile
    from .lineage import CONNECT_ATTEMPTS, CONNECT_BACKOFF_SECONDS
    from .om_client import OpenMetadata

    host, _, port = endpoints.starrocks.partition(":")
    connection = None
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            connection = pymysql.connect(host=host, port=int(port), user=configs.STARROCKS_USER, password=secrets.starrocks_password,
                                         connect_timeout=30, read_timeout=120, ssl={"ca": endpoints.starrocks_ca, "check_hostname": True})
            break
        except Exception as error:  # never echo the connection arguments
            if attempt + 1 == CONNECT_ATTEMPTS:
                raise RuntimeError(f"StarRocks login as {configs.STARROCKS_USER} failed ({type(error).__name__})") from None
            time.sleep(CONNECT_BACKOFF_SECONDS)
    try:
        with connection.cursor() as cursor:
            return tables_to_profile(OpenMetadata(endpoints.openmetadata, secrets.bot_token), cursor,
                                     configs.service_name(environment), configs.scope(products, environment), configs.DEFAULT_CATALOG)
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lakehouse_openmetadata")
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("--environment", choices=("prod", "uat"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if (args.task in ENVIRONMENT_TASKS) != bool(args.environment):
        parser.error("--environment is required for the StarRocks tasks and only for them")
    from . import configs

    endpoints = configs.Endpoints()
    try:
        products = load_products()
        if args.task in ENVIRONMENT_TASKS:
            mode = args.task.removeprefix("starrocks_")
            secrets = configs.Secrets(secret("ingestion-bot-token"), starrocks_password=secret("starrocks-password"))
            tables = None
            if mode in VALUE_MODES:
                tables = changed_tables(products, args.environment, secrets, endpoints)
                if not any(tables.values()):
                    raise Skip(f"no {args.environment} table changed since its latest profile")
                LOGGER.info("Tables to read: %s", json.dumps(tables, sort_keys=True))
            run_workflows(configs.starrocks_configs(products, args.environment, mode, secrets, endpoints, tables), mode)
            if tables is not None:  # again at the end: the task log keeps only the output's tail
                LOGGER.info("Read %d table(s): %s", sum(map(len, tables.values())), json.dumps(tables, sort_keys=True))
        elif args.task == "metabase":
            if not reachable(endpoints.metabase + "/api/health"):
                raise Skip("Metabase isn't running; its dashboards are left as they are")
            secrets = configs.Secrets(secret("ingestion-bot-token"), metabase_api_key=secret("metabase-api-key"))
            run_workflows([configs.metabase_config(products, secrets, endpoints)], "metadata")
        elif args.task == "airflow":
            secrets = configs.Secrets(secret("ingestion-bot-token"), airflow_password=secret("airflow-password"))
            run_workflows([configs.airflow_config(secrets, endpoints)], "metadata")
        elif args.task == "access":
            from .access import AccessSync, Keycloak
            from .access_model import PERSON_ROLES, PLATFORM_ADMIN_GROUP
            from .om_client import OpenMetadata

            keycloak = Keycloak(os.environ.get("LAKEHOUSE_KEYCLOAK_URL", "http://keycloak:8080"), "openmetadata-sync", secret("keycloak-sync-secret"))
            groups = {p.groups[r] for p in products for r in PERSON_ROLES} | {PLATFORM_ADMIN_GROUP}
            report = AccessSync(OpenMetadata(endpoints.openmetadata, secret("sync-bot-token")), products, keycloak.members(groups)).run()
            LOGGER.info("Access sync: %s", json.dumps(report, sort_keys=True))
        elif args.task == "lineage":
            from . import lineage
            from .om_client import OpenMetadata

            host, _, port = endpoints.starrocks.partition(":")
            tables, columns = lineage.read_gold(products, host, int(port), secret("starrocks-lineage-password"), endpoints.starrocks_ca)
            report = lineage.publish(OpenMetadata(endpoints.openmetadata, secret("sync-bot-token")), products, tables, columns)
            LOGGER.info("Lineage publish: %s", json.dumps(report, sort_keys=True))
        elif args.task == "grants":
            from . import grants
            from .om_client import OpenMetadata

            host, _, port = endpoints.starrocks.partition(":")
            password = secret("starrocks-grants-password")
            desired, grantees = grants.platform_model(products)
            sync = grants.GrantsSync(OpenMetadata(endpoints.openmetadata, secret("sync-bot-token")), products,
                                     lambda: grants.read_grants(host, int(port), password, endpoints.starrocks_ca), desired, grantees)
            report = sync.run()
            LOGGER.info("Access grants: %s", json.dumps(report, sort_keys=True))
            if report["failed"]:
                raise RuntimeError(f"{len(report['failed'])} object(s) could not be written")
        elif args.task == "agents":
            from . import agents
            from .om_client import OpenMetadata

            token = secret("sync-bot-token")
            sync = agents.AgentsSync(
                OpenMetadata(endpoints.openmetadata, token), agents.load_config(),
                sorted(p.name for p in products if p.repo is not None),
                lambda connection: run_workflows([configs.mcp_config(connection, configs.Secrets(token), endpoints)], "metadata"))
            try:
                report = sync.run()
            except agents.Skipped as reason:
                raise Skip(str(reason)) from None
            LOGGER.info("Agent catalog: %s", json.dumps(report, sort_keys=True))
            if report["failed"]:
                raise RuntimeError(f"{len(report['failed'])} agent catalog problem(s): {'; '.join(report['failed'])}")
    except Skip as reason:
        LOGGER.info("SKIP: %s", reason)
        return EXIT_SKIP
    except Exception as error:  # the message only; configurations and secrets are never printed
        LOGGER.error("FAILED: %s: %s", type(error).__name__, describe(error))
        return EXIT_FAILED
    return EXIT_DONE


if __name__ == "__main__":
    sys.exit(main())
