#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
# With the containerd image store, BuildKit adds a timestamped provenance attestation
# to every build, giving cached builds a new image ID and making Compose recreate
# running containers on every start. Builds here are local, so leave it out.
export BUILDX_NO_DEFAULT_ATTESTATIONS=1
# Each command passes only the enabled module files, so Compose would report the
# other modules' containers as orphans and suggest --remove-orphans, which would
# delete them. The modules are deliberately separate files of one project.
export COMPOSE_IGNORE_ORPHANS=true
TIMEOUT_SECONDS="${STARTUP_TIMEOUT_SECONDS:-600}"
SERVICES=(keycloak-db polaris-db rustfs ldap keycloak polaris)
STARROCKS_SERVICES=(starrocks-fe starrocks-be)
AIRFLOW_SERVICES=(airflow-postgres airflow-api-server airflow-scheduler airflow-dag-processor airflow-triggerer airflow-token-broker airflow-log-cleanup)
LIBRECHAT_SERVICES=(librechat-mongodb semantic-models-mcp starrocks-mcp glossary-mcp librechat)
METABASE_SERVICES=(metabase-db metabase metabase-sync)
OPENMETADATA_SERVICES=(openmetadata-db openmetadata-search openmetadata)
OPENMETADATA_DAG=platform-openmetadata_sync

if [[ -f .env ]]; then
  while IFS='=' read -r key value; do
    if [[ "$key" == JUPYTERHUB_HOST_PORT && -z "${JUPYTERHUB_HOST_PORT:-}" ]]; then JUPYTERHUB_HOST_PORT="$value"; fi
    if [[ "$key" == JUPYTER_ENABLED && -z "${JUPYTER_ENABLED:-}" ]]; then JUPYTER_ENABLED="$value"; fi
    if [[ "$key" == JENKINS_ENABLED && -z "${JENKINS_ENABLED:-}" ]]; then JENKINS_ENABLED="$value"; fi
    if [[ "$key" == STARROCKS_ENABLED && -z "${STARROCKS_ENABLED:-}" ]]; then STARROCKS_ENABLED="$value"; fi
    if [[ "$key" == LIBRECHAT_HOST_PORT && -z "${LIBRECHAT_HOST_PORT:-}" ]]; then LIBRECHAT_HOST_PORT="$value"; fi
    if [[ "$key" == METABASE_HOST_PORT && -z "${METABASE_HOST_PORT:-}" ]]; then METABASE_HOST_PORT="$value"; fi
    if [[ "$key" == OPENMETADATA_HOST_PORT && -z "${OPENMETADATA_HOST_PORT:-}" ]]; then OPENMETADATA_HOST_PORT="$value"; fi
  done < .env
fi
JUPYTERHUB_HOST_PORT="${JUPYTERHUB_HOST_PORT:-8000}"
enabled() { [[ "$(printf '%s' "${1:-true}" | tr '[:upper:]' '[:lower:]')" != false ]] && echo true || echo false; }
JUPYTER_ENABLED="$(enabled "${JUPYTER_ENABLED:-}")"
JENKINS_ENABLED="$(enabled "${JENKINS_ENABLED:-}")"
STARROCKS_ENABLED="$(enabled "${STARROCKS_ENABLED:-}")"
export JUPYTERHUB_HOST_PORT JUPYTER_ENABLED JENKINS_ENABLED STARROCKS_ENABLED

# Core always runs; each optional module adds its Compose file and services.
MODULE_FILES=()
if [[ "$JUPYTER_ENABLED" == true ]]; then MODULE_FILES+=(-f compose.jupyter.yml); SERVICES+=(jupyterhub); fi
if [[ "$JENKINS_ENABLED" == true ]]; then MODULE_FILES+=(-f compose.jenkins.yml); SERVICES+=(jenkins); fi
if [[ "$STARROCKS_ENABLED" == true ]]; then MODULE_FILES+=(-f compose.starrocks.yml); SERVICES+=("${STARROCKS_SERVICES[@]}"); fi
# ${arr[@]+...} keeps an empty array safe under set -u in bash 3.2.
COMPOSE=(docker compose -f compose.core.yml ${MODULE_FILES[@]+"${MODULE_FILES[@]}"})
AIRFLOW_COMPOSE=("${COMPOSE[@]}" -f compose.airflow.yml --profile airflow)
# The LibreChat data agent needs StarRocks: its file is only used with compose.starrocks.yml.
LIBRECHAT_COMPOSE=("${COMPOSE[@]}" -f compose.librechat.yml --profile librechat)
# Metabase BI needs StarRocks too: its file is only used with compose.starrocks.yml.
METABASE_COMPOSE=("${COMPOSE[@]}" -f compose.metabase.yml --profile metabase)
# OpenMetadata reads StarRocks, Airflow and (when running) Metabase: only used with compose.starrocks.yml.
OPENMETADATA_COMPOSE=("${COMPOSE[@]}" -f compose.openmetadata.yml --profile openmetadata)
# The scheduled reconciler (Keycloak groups to Polaris and StarRocks) is set up by the product
# bootstrap; once it exists, start and stop manage it with the rest of the stack.
RECONCILER_COMPOSE=(docker compose -f compose.core.yml --profile scheduled-reconciliation)
reconciler_exists() { docker inspect lakehouse-local-polaris-group-reconciler-1 >/dev/null 2>&1; }

usage() { echo "Usage: scripts/lakehouse.sh {start|status|stop|start-airflow|airflow-status|stop-airflow|start-librechat|librechat-status|stop-librechat|start-metabase|metabase-status [--sync-now]|stop-metabase|start-openmetadata|openmetadata-status [--sync-now]|stop-openmetadata|glossary-certify PRODUCT [--env prod|uat] [--include-retired] [--dry-run]|reconcile-starrocks [--dry-run]|rotate-checkpoint-keys [--product FILE]|rotate-lineage-keys [--product FILE]|reset [--yes|--dry-run]}" >&2; }

# The staged checkpoint keys are bind-mounted into the Hub and the Airflow scheduler; create the
# folder first so Docker never creates it, and say which buckets still lack a key.
prepare_checkpoint_keys() {
  mkdir -p "$ROOT_DIR/.runtime/container-mounts/checkpoint-keys"
  chmod 755 "$ROOT_DIR/.runtime/container-mounts/checkpoint-keys"
  python3 infra/rustfs/bootstrap-checkpoint-keys.py --check-staged
}

# Spark lineage keys (intent 20261202-spark-openlineage-capture) are staged here and bind-mounted
# into the Hub and the Airflow scheduler; create the folders first so Docker never creates them.
prepare_lineage_dirs() {
  local dir
  for dir in lineage-keys lineage-reader-keys; do
    mkdir -p "$ROOT_DIR/.runtime/container-mounts/$dir"
    chmod 755 "$ROOT_DIR/.runtime/container-mounts/$dir"
  done
}

require_tools() {
  command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker is required." >&2; return 1; }
  docker compose version >/dev/null 2>&1 || { echo "ERROR: Docker Compose V2 is required." >&2; return 1; }
  command -v python3 >/dev/null 2>&1 || { echo "ERROR: Python 3 is required." >&2; return 1; }
}

service_state() {
  local service="$1" container
  container="$("${COMPOSE[@]}" ps -q "$service")"
  if [[ -z "$container" ]]; then echo stopped; return; fi
  docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unavailable
}

show_status() {
  local service state
  for service in "${SERVICES[@]}"; do
    state="$(service_state "$service")"
    printf '%-16s %s\n' "$service" "$state"
  done
  # The scheduled sync (optional profile): unhealthy means no cycle succeeded lately.
  state="$(docker inspect --format '{{.State.Status}}{{if .State.Health}} ({{.State.Health.Status}}){{end}}' lakehouse-local-polaris-group-reconciler-1 2>/dev/null || true)"
  if [[ -n "$state" ]]; then printf '%-16s %s\n' "reconciler" "$state"; fi
  # Polaris audit purge (hourly; unhealthy means no run succeeded lately) and the export views.
  state="$(docker inspect --format '{{.State.Status}}{{if .State.Health}} ({{.State.Health.Status}}){{end}}' lakehouse-local-polaris-audit-purge-1 2>/dev/null || true)"
  printf '%-16s %s\n' "audit-purge" "${state:-not created}"
  # Storage credential refusals in the last hour (intent 20261130-airflow-run-hygiene, FR-4):
  # above 0, Spark writes fail at once; see docs/reference/limitations.md. Counts only, never keys.
  refusals="$(docker logs --since 1h lakehouse-local-rustfs-1 2>&1 | grep -cE 'S3Error \{ code: (ExpiredToken|InvalidAccessKeyId|AccessDenied)' || true)"
  printf '%-16s %s\n' "rustfs-auth" "${refusals:-0} credential refusal(s) in the last hour"
  # Spark lineage bucket: versioning, events in the last hour, oldest event (lifecycle working).
  python3 infra/rustfs/bootstrap-lineage.py --status 2>/dev/null || printf '%-16s %s\n' "lineage" "status unavailable"
  # StarRocks audit capture (AuditLoader plugin and staging table) and the audit catalogs
  # (polaris_audit, airflow_audit); silent when StarRocks is off or down.
  if [[ "$STARROCKS_ENABLED" == true && "$(service_state starrocks-fe)" == healthy ]]; then
    python3 infra/starrocks/audit_capture.py --status 2>/dev/null || true
    python3 infra/starrocks/audit_catalogs.py --status 2>/dev/null || true
  fi
}

wait_for_services() {
  local start=$SECONDS service state all_ready
  while true; do
    all_ready=true
    for service in "$@"; do
      state="$(service_state "$service")"
      [[ "$state" == healthy ]] || all_ready=false
    done
    [[ "$all_ready" == true ]] && return 0
    if (( SECONDS - start >= TIMEOUT_SECONDS )); then
      echo "ERROR: Readiness timed out after ${TIMEOUT_SECONDS}s. Provider state:" >&2
      show_status >&2
      return 1
    fi
    sleep 3
  done
}

# prepare-runtime.py replaces Polaris's staged properties file when its content changes, but a
# running container keeps reading the old file (single-file mount): recreate Polaris when the
# staged content differs from what it last started with (intent 20261126-polaris-audit-capture, BR-4).
restart_polaris_if_changed() {
  local state_file="$ROOT_DIR/.runtime/state/polaris-properties.sha256" current recorded
  current="$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' \
    "$ROOT_DIR/.runtime/container-mounts/polaris-application.properties")"
  recorded="$(cat "$state_file" 2>/dev/null || true)"
  if [[ "$current" != "$recorded" ]]; then
    echo "Polaris configuration changed; recreating Polaris."
    "${COMPOSE[@]}" up -d --no-deps --force-recreate polaris
    wait_for_services polaris
    mkdir -p "$ROOT_DIR/.runtime/state" && chmod 700 "$ROOT_DIR/.runtime/state"
    printf '%s\n' "$current" > "$state_file"
  fi
}

# Logins, schema audit_export and its views over Polaris's audit tables, then the hourly purge.
# A failure warns and the start continues (BR-22): Polaris is unaffected, and the audit product's
# Polaris source stays unavailable until it is fixed.
setup_polaris_audit_export() {
  if ! "${COMPOSE[@]}" --profile audit-export-init run --rm polaris-audit-export-init; then
    echo "WARNING: Polaris audit export failed; the audit product's Polaris source is unavailable (see the output above)." >&2
  fi
  "${COMPOSE[@]}" up -d polaris-audit-purge || echo "WARNING: the Polaris audit purge service did not start." >&2
}

start_stack() {
  require_tools
  if ! [[ "$TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: STARTUP_TIMEOUT_SECONDS must be a positive integer." >&2
    return 2
  fi
  python3 scripts/setup/prepare-runtime.py
  prepare_lineage_dirs
  # Airflow runs and the Spark smoke checks use the shared Spark runtime image.
  docker build -t local/lakehouse-spark-runtime:3.5.9_1.10.2 -f infra/spark-runtime/Dockerfile .
  if [[ "$JUPYTER_ENABLED" == true ]]; then
    python3 scripts/setup/prepare-jupyterhub-broker-certificates.py
    JUPYTERHUB_BROKER_CA_HOST_PATH="$ROOT_DIR/.runtime/container-mounts/jupyterhub-broker-ca.crt"
    JUPYTERHUB_CHECKPOINT_KEYS_HOST_DIR="$ROOT_DIR/.runtime/container-mounts/checkpoint-keys"
    JUPYTERHUB_LINEAGE_KEYS_HOST_DIR="$ROOT_DIR/.runtime/container-mounts/lineage-keys"
    JUPYTERHUB_LINEAGE_READER_KEYS_HOST_DIR="$ROOT_DIR/.runtime/container-mounts/lineage-reader-keys"
    export JUPYTERHUB_BROKER_CA_HOST_PATH JUPYTERHUB_CHECKPOINT_KEYS_HOST_DIR JUPYTERHUB_LINEAGE_KEYS_HOST_DIR JUPYTERHUB_LINEAGE_READER_KEYS_HOST_DIR
    python3 scripts/setup/check-jupyter-user-network.py
    python3 scripts/setup/validate-jupyterhub-credentials.py
    # A first bootstrap starts the stack before the keys exist; spawns then fail only for those buckets.
    prepare_checkpoint_keys || echo "NOTICE: Jupyter servers of the products above get no checkpoint key until the product bootstrap runs."
    docker build -t local/lakehouse-jupyter-singleuser:6.1.1-spark \
      -f infra/jupyter/singleuser/Dockerfile .
    "${COMPOSE[@]}" build jupyterhub
  fi
  "${COMPOSE[@]}" up -d --build keycloak-db polaris-db rustfs ldap
  wait_for_services keycloak-db polaris-db rustfs ldap
  # The platform's Spark lineage bucket and keys (idempotent); without them runs record no lineage.
  python3 infra/rustfs/bootstrap-lineage.py || echo "WARNING: Spark lineage storage was not set up; Spark runs record no lineage until the next start." >&2
  "${COMPOSE[@]}" --profile schema-init run --rm polaris-schema-init
  "${COMPOSE[@]}" up -d keycloak polaris
  wait_for_services keycloak polaris
  restart_polaris_if_changed
  python3 infra/keycloak/bootstrap-realm.py
  setup_polaris_audit_export
  if [[ "$JUPYTER_ENABLED" == true ]]; then
    # The Hub mounts the StarRocks CA (for user servers): create it first, or Docker would
    # create a directory in its place. The script only creates or checks the files.
    python3 scripts/setup/prepare-starrocks-certificates.py
    "${COMPOSE[@]}" up -d jupyterhub
    wait_for_services jupyterhub
  else
    echo "NOTICE: JupyterHub is disabled (JUPYTER_ENABLED=false); not started."
  fi
  if [[ "$JENKINS_ENABLED" == true ]]; then
    "${COMPOSE[@]}" build jenkins
    "${COMPOSE[@]}" up -d jenkins
    wait_for_services jenkins
  else
    echo "NOTICE: Jenkins is disabled (JENKINS_ENABLED=false); not started."
  fi
  if [[ "$STARROCKS_ENABLED" == true ]]; then
    python3 scripts/setup/prepare-starrocks-certificates.py
    # The FE mounts the built AuditLoader package from here (audit_capture.py fills it).
    mkdir -p .runtime/starrocks-audit && chmod 700 .runtime/starrocks-audit
    "${COMPOSE[@]}" up -d "${STARROCKS_SERVICES[@]}"
    wait_for_services "${STARROCKS_SERVICES[@]}"
    python3 infra/starrocks/bootstrap-starrocks.py --runtime-only
    echo "StarRocks is ready. SQL: 127.0.0.1:${STARROCKS_QUERY_PORT:-9030} (log in with scripts/clients/starrocks-login.sh <user>)."
  else
    echo "NOTICE: StarRocks is disabled (STARROCKS_ENABLED=false); not started."
  fi
  if reconciler_exists; then
    "${RECONCILER_COMPOSE[@]}" up -d polaris-group-reconciler
  else
    echo "NOTICE: the scheduled reconciler is not set up yet; scripts/bootstrap-default-product.sh starts it."
  fi
  echo "Core providers are ready. Keycloak: http://127.0.0.1:${KEYCLOAK_HOST_PORT:-8080}; Polaris: http://127.0.0.1:${POLARIS_HOST_PORT:-8181}; RustFS console: http://127.0.0.1:${RUSTFS_CONSOLE_HOST_PORT:-9001}."
  if [[ "$JUPYTER_ENABLED" == true ]]; then echo "JupyterHub: http://jupyterhub.localhost:${JUPYTERHUB_HOST_PORT}"; fi
  if [[ "$JENKINS_ENABLED" == true ]]; then echo "Jenkins: http://127.0.0.1:${JENKINS_HOST_PORT:-8090}"; fi
}

prepare_airflow_environment() {
  AIRFLOW_UID="${AIRFLOW_UID:-$(id -u)}"
  if [[ -z "${DOCKER_GID:-}" ]]; then
    if [[ "$(uname -s)" == Darwin ]]; then
      # Docker Desktop exposes its VM socket inside containers as root:102;
      # macOS stat reports the host-side socket group (typically staff, gid 1).
      DOCKER_GID=102
    else
      DOCKER_GID="$(stat -c '%g' /var/run/docker.sock 2>/dev/null || stat -f '%g' /var/run/docker.sock 2>/dev/null || printf '0')"
    fi
  fi
  # Airflow clones its Git Bundles into this repository; the workload repository is not referenced locally.
  LAKEHOUSE_BUNDLE_HOST_ROOT="${LAKEHOUSE_BUNDLE_HOST_ROOT:-${ROOT_DIR}/.runtime/airflow-dag-bundles}"
  LAKEHOUSE_BUNDLE_CONTAINER_ROOT="${LAKEHOUSE_BUNDLE_CONTAINER_ROOT:-/opt/airflow/dag_bundles}"
  LAKEHOUSE_BROKER_CA_HOST_PATH="${LAKEHOUSE_BROKER_CA_HOST_PATH:-${ROOT_DIR}/.runtime/container-mounts/airflow-token-broker-ca.crt}"
  LAKEHOUSE_STARROCKS_CA_HOST_PATH="${LAKEHOUSE_STARROCKS_CA_HOST_PATH:-${ROOT_DIR}/.runtime/container-mounts/starrocks-ca.crt}"
  LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR="${ROOT_DIR}/.runtime/container-mounts/checkpoint-keys"
  LAKEHOUSE_LINEAGE_KEYS_HOST_DIR="${ROOT_DIR}/.runtime/container-mounts/lineage-keys"
  LAKEHOUSE_LINEAGE_READER_KEYS_HOST_DIR="${ROOT_DIR}/.runtime/container-mounts/lineage-reader-keys"
  prepare_lineage_dirs
  LAKEHOUSE_BUNDLE_CONFIG_LIST="$(python3 scripts/setup/airflow-bundle-config.py)"
  LAKEHOUSE_HOST_ROOT="$ROOT_DIR"
  export LAKEHOUSE_HOST_ROOT
  AIRFLOW_HOST_PORT="${AIRFLOW_HOST_PORT:-8085}"
  export AIRFLOW_UID DOCKER_GID LAKEHOUSE_BUNDLE_HOST_ROOT
  export LAKEHOUSE_BUNDLE_CONTAINER_ROOT LAKEHOUSE_BROKER_CA_HOST_PATH LAKEHOUSE_STARROCKS_CA_HOST_PATH LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR LAKEHOUSE_BUNDLE_CONFIG_LIST AIRFLOW_HOST_PORT
  export LAKEHOUSE_LINEAGE_KEYS_HOST_DIR LAKEHOUSE_LINEAGE_READER_KEYS_HOST_DIR
}

airflow_service_state() {
  local service="$1" container
  container="$("${AIRFLOW_COMPOSE[@]}" ps -q "$service")"
  if [[ -z "$container" ]]; then echo stopped; return; fi
  docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unavailable
}

show_airflow_status() {
  local service state
  for service in keycloak-db polaris-db rustfs ldap keycloak polaris "${AIRFLOW_SERVICES[@]}"; do
    state="$(airflow_service_state "$service")"
    printf '%-24s %s\n' "$service" "$state"
  done
}

wait_for_airflow_services() {
  local start=$SECONDS service state all_ready
  while true; do
    all_ready=true
    for service in "$@"; do
      state="$(airflow_service_state "$service")"
      # The scheduler, DAG processor, and triggerer do not define Docker
      # healthchecks; their running state is the available readiness signal.
      [[ "$state" == healthy || "$state" == running ]] || all_ready=false
    done
    [[ "$all_ready" == true ]] && return 0
    if (( SECONDS - start >= TIMEOUT_SECONDS )); then
      echo "ERROR: Airflow readiness timed out after ${TIMEOUT_SECONDS}s." >&2
      show_airflow_status >&2
      return 1
    fi
    sleep 3
  done
}

# Airflow audit export (intent 20261130-airflow-audit-exposure, AR-14): `drop` before airflow-init
# migrates (views over Airflow's tables can block an upgrade's migration), `apply` after it.
# A failure warns and start-airflow continues: Airflow is unaffected, and the audit product's
# Airflow bronze fails visibly until the next start-airflow.
airflow_audit_export() {
  local mode="$1"
  if ! "${AIRFLOW_COMPOSE[@]}" --profile airflow-audit-export run --rm airflow-audit-export-init "$mode"; then
    echo "WARNING: Airflow audit export (${mode}) failed; the audit product's Airflow source is unavailable (see the output above)." >&2
  fi
}

# Spark run containers (intent 20261130-airflow-run-hygiene, FR-2): leftovers older than the
# broker's maximum run lifetime are removed by the next run's create_cluster.
show_airflow_run_containers() {
  local ids summary
  ids="$(docker ps -aq --filter label=lakehouse-local.role=airflow-spark-run)"
  if [[ -z "$ids" ]]; then
    summary="0 (0 older than 24h)"
  else
    # shellcheck disable=SC2086
    summary="$(docker inspect --format '{{.Created}}' $ids | python3 -c '
import datetime as d, sys
now = d.datetime.now(d.timezone.utc)
times = [d.datetime.fromisoformat(line.strip()[:19] + "+00:00") for line in sys.stdin if line.strip()]
print(f"{len(times)} ({sum(now - t > d.timedelta(hours=24) for t in times)} older than 24h)")')"
  fi
  printf '%-24s %s\n' "spark-run-containers" "$summary"
}

show_airflow_audit_export_status() {
  local container views
  container="$("${AIRFLOW_COMPOSE[@]}" ps -q airflow-postgres)"
  [[ -n "$container" ]] || return 0
  views="$(docker exec "$container" psql -U airflow -d airflow -Atc "SELECT count(*) FROM information_schema.views WHERE table_schema = 'audit_export'" 2>/dev/null || true)"
  printf '%-24s %s\n' "audit-export" "views ${views:-?}/4"
}

start_airflow() {
  require_tools
  if ! [[ "$TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: STARTUP_TIMEOUT_SECONDS must be a positive integer." >&2
    return 2
  fi
  prepare_airflow_environment
  python3 scripts/setup/prepare-runtime.py
  bash scripts/setup/provision-airflow-secrets.sh
  python3 scripts/setup/prepare-airflow-broker-certificates.py
  # Every run mounts its product environment's checkpoint key; refuse to start without them.
  prepare_checkpoint_keys
  local fingerprint recorded
  # Bundles and broker writers follow data-products/*.yaml; the broker reads its writers only at start.
  fingerprint="$(python3 scripts/setup/stage-airflow-writers.py)"
  recorded="$(python3 scripts/setup/airflow-bundle-state.py read)"
  python3 infra/airflow/validate-bundle-config.py --host-paths
  # Airflow applies sparse_dirs only on the first clone; update existing checkouts.
  python3 scripts/setup/sync-bundle-checkouts.py
  "${COMPOSE[@]}" up -d --build keycloak-db polaris-db rustfs ldap
  wait_for_services keycloak-db polaris-db rustfs ldap
  "${COMPOSE[@]}" --profile schema-init run --rm polaris-schema-init
  "${COMPOSE[@]}" up -d keycloak polaris
  wait_for_services keycloak polaris
  restart_polaris_if_changed
  python3 infra/keycloak/bootstrap-realm.py \
    --airflow-secret-file .runtime/credentials/keycloak-airflow-client-secret
  docker build -t local/lakehouse-spark-runtime:3.5.9_1.10.2 -f infra/spark-runtime/Dockerfile .
  # Airflow's database first (with TLS for the audit login), and the audit views dropped
  # before airflow-init migrates; they are re-created below.
  "${AIRFLOW_COMPOSE[@]}" up -d airflow-postgres
  wait_for_airflow_services airflow-postgres
  airflow_audit_export drop
  "${AIRFLOW_COMPOSE[@]}" up --build -d airflow-api-server airflow-scheduler airflow-dag-processor airflow-triggerer airflow-token-broker airflow-log-cleanup
  if [[ "$fingerprint" != "$recorded" ]]; then
    "${AIRFLOW_COMPOSE[@]}" up -d --no-deps --force-recreate airflow-token-broker
  fi
  wait_for_airflow_services airflow-postgres airflow-api-server airflow-scheduler airflow-dag-processor airflow-triggerer airflow-token-broker
  airflow_audit_export apply
  AIRFLOW_DAG_VERIFY_TIMEOUT_SECONDS="$TIMEOUT_SECONDS" bash scripts/verify/airflow-dags.sh
  python3 scripts/setup/airflow-bundle-state.py record "$fingerprint"
  echo "Airflow is ready at http://127.0.0.1:${AIRFLOW_HOST_PORT}; each data product's production and UAT Bundles are registered (no DAG was run)."
}

librechat_service_state() {
  local service="$1" container
  container="$("${LIBRECHAT_COMPOSE[@]}" ps -q "$service" 2>/dev/null)"
  if [[ -z "$container" ]]; then echo stopped; return; fi
  docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unavailable
}

show_librechat_status() {
  local service state
  for service in keycloak starrocks-fe "${LIBRECHAT_SERVICES[@]}"; do
    if [[ "$service" == keycloak || "$service" == starrocks-fe ]]; then state="$(service_state "$service")"; else state="$(librechat_service_state "$service")"; fi
    printf '%-24s %s\n' "$service" "$state"
  done
  python3 scripts/setup/register-openmetadata-mcp-client.py --status
}

wait_for_librechat_services() {
  local start=$SECONDS service state all_ready
  while true; do
    all_ready=true
    for service in "$@"; do
      state="$(librechat_service_state "$service")"
      [[ "$state" == healthy ]] || all_ready=false
    done
    [[ "$all_ready" == true ]] && return 0
    if (( SECONDS - start >= TIMEOUT_SECONDS )); then
      echo "ERROR: LibreChat readiness timed out after ${TIMEOUT_SECONDS}s." >&2
      show_librechat_status >&2
      return 1
    fi
    sleep 3
  done
}

# The LibreChat data agent (intent 20261208-librechat-semantic-agent): its own module, started
# and stopped on demand on top of a running platform with StarRocks.
start_librechat() {
  require_tools
  if ! [[ "$TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: STARTUP_TIMEOUT_SECONDS must be a positive integer." >&2
    return 2
  fi
  if [[ "$STARROCKS_ENABLED" != true ]]; then
    echo "ERROR: the LibreChat data agent queries StarRocks, which is disabled (STARROCKS_ENABLED=false)." >&2
    return 2
  fi
  local state
  for service in keycloak starrocks-fe; do
    state="$(service_state "$service")"
    if [[ "$state" != healthy ]]; then
      echo "ERROR: $service is $state; start the platform first (scripts/lakehouse.sh start)." >&2
      return 2
    fi
  done
  # The StarRocks OAuth2 client secret (core runtime), then LibreChat's own secrets; the
  # latter refuses, with instructions, until the Anthropic API key is in place.
  python3 scripts/setup/prepare-runtime.py
  # The Glossary Steward's OpenMetadata sign-in client, when OpenMetadata answers (never fails).
  python3 scripts/setup/register-openmetadata-mcp-client.py
  python3 scripts/setup/prepare-librechat.py || return 2
  # Keycloak joins network librechat-identity and the FE network starrocks-agent with the
  # OAuth2 settings; Compose recreates them only when their configuration changed.
  "${COMPOSE[@]}" up -d keycloak starrocks-fe
  wait_for_services keycloak starrocks-fe
  python3 infra/keycloak/bootstrap-realm.py \
    --librechat-secret-file .runtime/credentials/keycloak-librechat-client-secret
  # Every person's agent login ('<name>'@'<agent subnet>'), and the LDAP bind pattern an FE
  # restart resets.
  python3 infra/starrocks/reconcile-starrocks-users.py
  "${LIBRECHAT_COMPOSE[@]}" up --build -d "${LIBRECHAT_SERVICES[@]}"
  wait_for_librechat_services "${LIBRECHAT_SERVICES[@]}"
  echo "LibreChat is ready at http://127.0.0.1:${LIBRECHAT_HOST_PORT:-3080}: sign in with your Keycloak user and pick up the Lakehouse Data Agent, or the Glossary Steward (product owners; it signs in to OpenMetadata)."
}

stop_librechat() {
  "${LIBRECHAT_COMPOSE[@]}" stop "${LIBRECHAT_SERVICES[@]}"
}

metabase_service_state() {
  local service="$1" container
  container="$("${METABASE_COMPOSE[@]}" ps -q "$service" 2>/dev/null)"
  if [[ -z "$container" ]]; then echo stopped; return; fi
  docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unavailable
}

show_metabase_status() {
  local service state
  for service in ldap keycloak starrocks-fe "${METABASE_SERVICES[@]}"; do
    case "$service" in
      ldap|keycloak|starrocks-fe) state="$(service_state "$service")" ;;
      *) state="$(metabase_service_state "$service")" ;;
    esac
    printf '%-24s %s\n' "$service" "$state"
  done
  # The sync's last cycle (state.json in its volume), read without starting the service.
  if docker volume inspect lakehouse-local_metabase-models-cache >/dev/null 2>&1; then
    docker run --rm --network none -v lakehouse-local_metabase-models-cache:/state:ro --entrypoint cat \
      local/lakehouse-metabase-sync:1.0.0 /state/state.json 2>/dev/null | python3 scripts/operations/metabase-sync-status.py
  else
    echo "Metabase sync: no cycle has run yet."
  fi
}

wait_for_metabase_services() {
  local start=$SECONDS service state all_ready
  while true; do
    all_ready=true
    for service in "$@"; do
      state="$(metabase_service_state "$service")"
      [[ "$state" == healthy ]] || all_ready=false
    done
    [[ "$all_ready" == true ]] && return 0
    if (( SECONDS - start >= TIMEOUT_SECONDS )); then
      echo "ERROR: Metabase readiness timed out after ${TIMEOUT_SECONDS}s." >&2
      show_metabase_status >&2
      return 1
    fi
    sleep 3
  done
}

# Metabase BI (intent 20261209-metabase-bi): its own module, started and stopped on demand
# on top of a running platform with StarRocks (application design C4).
start_metabase() {
  require_tools
  if ! [[ "$TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: STARTUP_TIMEOUT_SECONDS must be a positive integer." >&2
    return 2
  fi
  if [[ "$STARROCKS_ENABLED" != true ]]; then
    echo "ERROR: Metabase queries StarRocks, which is disabled (STARROCKS_ENABLED=false)." >&2
    return 2
  fi
  local state
  for service in ldap keycloak starrocks-fe; do
    state="$(service_state "$service")"
    if [[ "$state" != healthy ]]; then
      echo "ERROR: $service is $state; start the platform first (scripts/lakehouse.sh start)." >&2
      return 2
    fi
  done
  # Core secrets (the LDAP bind ldap-metabase-password among them), then the module's own.
  python3 scripts/setup/prepare-runtime.py
  python3 scripts/setup/prepare-metabase.py || return 2
  # LDAP seeds cn=metabase and joins metabase-identity with Keycloak; the FE joins starrocks-bi.
  # Compose recreates them only when their configuration changed.
  "${COMPOSE[@]}" up -d ldap keycloak starrocks-fe
  wait_for_services ldap keycloak starrocks-fe
  python3 infra/keycloak/bootstrap-realm.py \
    --metabase-sync-secret-file .runtime/credentials/metabase-sync-client-secret
  # The BI roles (with every product's roles and grants), then the BI users from their password files.
  python3 infra/starrocks/bootstrap-starrocks.py --skip-smoke
  python3 infra/starrocks/reconcile-starrocks-users.py --create-bi
  "${METABASE_COMPOSE[@]}" up --build -d metabase-db metabase
  wait_for_metabase_services metabase-db metabase
  python3 infra/metabase/bootstrap-metabase.py
  # The first sync cycle in the foreground, so its result shows here; then the service.
  "${METABASE_COMPOSE[@]}" build metabase-sync
  "${METABASE_COMPOSE[@]}" run --rm --no-deps metabase-sync python -m metabase_sync --once \
    || echo "WARNING: the first Metabase sync cycle was not clean; see scripts/lakehouse.sh metabase-status." >&2
  "${METABASE_COMPOSE[@]}" up -d --no-deps metabase-sync
  echo "Metabase is ready at http://127.0.0.1:${METABASE_HOST_PORT:-3000}: sign in with your LDAP username (or email) and password."
}

stop_metabase() {
  "${METABASE_COMPOSE[@]}" stop metabase-sync metabase metabase-db
}

openmetadata_service_state() {
  local service="$1" container
  container="$("${OPENMETADATA_COMPOSE[@]}" ps -q "$service" 2>/dev/null)"
  if [[ -z "$container" ]]; then echo stopped; return; fi
  docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unavailable
}

wait_for_openmetadata_services() {
  local start=$SECONDS service all_ready
  while true; do
    all_ready=true
    for service in "$@"; do
      [[ "$(openmetadata_service_state "$service")" == healthy ]] || all_ready=false
    done
    [[ "$all_ready" == true ]] && return 0
    if (( SECONDS - start >= TIMEOUT_SECONDS )); then
      echo "ERROR: OpenMetadata readiness timed out after ${TIMEOUT_SECONDS}s." >&2
      for service in "$@"; do printf '%-24s %s\n' "$service" "$(openmetadata_service_state "$service")" >&2; done
      return 1
    fi
    sleep 5
  done
}

# Pause or unpause the platform DAG (BR-8.6); the DAG processor may need a moment to register it.
openmetadata_dag() {
  local action="$1" start=$SECONDS
  until "${AIRFLOW_COMPOSE[@]}" exec -T airflow-scheduler airflow dags "$action" "$OPENMETADATA_DAG" >/dev/null 2>&1; do
    if (( SECONDS - start >= 180 )); then
      echo "WARNING: could not $action $OPENMETADATA_DAG (is Airflow running?)." >&2
      return 1
    fi
    sleep 10
  done
}

show_openmetadata_status() {
  local service
  for service in keycloak starrocks-fe; do printf '%-24s %s\n' "$service" "$(service_state "$service")"; done
  for service in "${OPENMETADATA_SERVICES[@]}"; do printf '%-24s %s\n' "$service" "$(openmetadata_service_state "$service")"; done
  python3 scripts/operations/openmetadata-status.py || true
}

# OpenMetadata (intent 20261217-openmetadata): its own module, on top of a running platform with
# StarRocks and Airflow (application design C1, C2, S1).
start_openmetadata() {
  require_tools
  if ! [[ "$TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo "ERROR: STARTUP_TIMEOUT_SECONDS must be a positive integer." >&2
    return 2
  fi
  if [[ "$STARROCKS_ENABLED" != true ]]; then
    echo "ERROR: OpenMetadata catalogs StarRocks, which is disabled (STARROCKS_ENABLED=false)." >&2
    return 2
  fi
  local state
  for service in ldap keycloak starrocks-fe; do
    state="$(service_state "$service")"
    if [[ "$state" != healthy ]]; then
      echo "ERROR: $service is $state; start the platform first (scripts/lakehouse.sh start)." >&2
      return 2
    fi
  done
  prepare_airflow_environment
  state="$(airflow_service_state airflow-api-server)"
  if [[ "$state" != healthy ]]; then
    echo "ERROR: airflow-api-server is $state; OpenMetadata's sync runs in Airflow: run scripts/lakehouse.sh start-airflow first." >&2
    return 2
  fi
  python3 scripts/setup/prepare-runtime.py
  python3 scripts/setup/prepare-openmetadata.py || return 2
  # Keycloak (alias on openmetadata-identity) and the FE (openmetadata-ingest) join the module's
  # networks; Compose recreates them only when their configuration changed.
  "${COMPOSE[@]}" up -d ldap keycloak starrocks-fe
  wait_for_services ldap keycloak starrocks-fe
  python3 infra/keycloak/bootstrap-realm.py \
    --openmetadata-secret-file .runtime/credentials/openmetadata-oidc-client-secret \
    --openmetadata-sync-secret-file .runtime/credentials/openmetadata-sync-client-secret
  # The roles openmetadata_reader, openmetadata_lineage and openmetadata_grants, then the users from their password files.
  python3 infra/starrocks/bootstrap-starrocks.py --skip-smoke
  python3 infra/starrocks/reconcile-starrocks-users.py --create-openmetadata
  # Airflow: the platform bundle, the host root and the network (recreated only when changed),
  # then the Viewer openmetadata-ingest.
  "${AIRFLOW_COMPOSE[@]}" up -d --no-deps airflow-api-server airflow-scheduler airflow-dag-processor
  wait_for_airflow_services airflow-api-server airflow-scheduler
  "${AIRFLOW_COMPOSE[@]}" run --rm --no-deps \
    -e AIRFLOW_BROKER_VIEWER_USERNAME=openmetadata-ingest \
    -e AIRFLOW_BROKER_VIEWER_PASSWORD_FILE=/run/secrets/openmetadata-airflow-password \
    -v "$ROOT_DIR/.runtime/container-mounts/openmetadata/airflow-password:/run/secrets/openmetadata-airflow-password:ro" \
    airflow-init python /opt/airflow/scripts/ensure-broker-viewer.py
  # Metabase, when running: the ingestion group and API key (bootstrap-metabase.py step 6).
  if [[ "$(metabase_service_state metabase)" == healthy ]]; then
    "${METABASE_COMPOSE[@]}" up -d --no-deps metabase
    wait_for_metabase_services metabase
    python3 infra/metabase/bootstrap-metabase.py
  fi
  "${OPENMETADATA_COMPOSE[@]}" up -d "${OPENMETADATA_SERVICES[@]}"
  wait_for_openmetadata_services "${OPENMETADATA_SERVICES[@]}"
  python3 infra/openmetadata/bootstrap-openmetadata.py
  openmetadata_dag unpause
  "${AIRFLOW_COMPOSE[@]}" exec -T airflow-scheduler airflow dags trigger "$OPENMETADATA_DAG" >/dev/null \
    && echo "The first OpenMetadata sync was triggered; follow it with scripts/lakehouse.sh openmetadata-status."
  echo "OpenMetadata is ready at http://localhost:${OPENMETADATA_HOST_PORT:-8585}: sign in with Keycloak."
}

stop_openmetadata() {
  if [[ -n "$("${OPENMETADATA_COMPOSE[@]}" ps -q 2>/dev/null)" ]]; then
    if [[ "$(airflow_service_state airflow-scheduler 2>/dev/null)" == healthy ]]; then openmetadata_dag pause || true; fi
  fi
  local runs
  runs="$(docker ps -aq --filter label=lakehouse-local.role=openmetadata-ingestion)"
  if [[ -n "$runs" ]]; then docker rm --force $runs >/dev/null; fi
  "${OPENMETADATA_COMPOSE[@]}" stop "${OPENMETADATA_SERVICES[@]}" openmetadata-migrate
}

case "${1:-}" in
  start) start_stack ;;
  reset) require_tools; python3 scripts/operations/reset-lakehouse.py "${@:2}" ;;
  reconcile-starrocks) require_tools; python3 infra/starrocks/reconcile-starrocks-users.py "${@:2}" ;;
  rotate-checkpoint-keys) require_tools; python3 infra/rustfs/bootstrap-checkpoint-keys.py --rotate "${@:2}" ;;
  rotate-lineage-keys) require_tools; python3 infra/rustfs/bootstrap-lineage.py --rotate "${@:2}" ;;
  status) require_tools; show_status ;;
  start-airflow) start_airflow ;;
  start-librechat) start_librechat ;;
  librechat-status) require_tools; show_librechat_status ;;
  stop-librechat)
    require_tools
    stop_librechat
    echo "LibreChat and its MCP servers stopped; conversations (volume librechat-mongodb) and model copies were preserved."
    ;;
  start-metabase) start_metabase ;;
  metabase-status)
    require_tools
    if [[ "${2:-}" == --sync-now ]]; then
      "${METABASE_COMPOSE[@]}" exec -T metabase-sync python -m metabase_sync --once || true
    elif [[ -n "${2:-}" ]]; then
      usage; exit 2
    fi
    show_metabase_status
    ;;
  stop-metabase)
    require_tools
    stop_metabase
    echo "Metabase and its sync stopped; its database (volume metabase-db-data) and model copies were preserved."
    ;;
  start-openmetadata) start_openmetadata ;;
  openmetadata-status)
    require_tools
    prepare_airflow_environment
    if [[ "${2:-}" == --sync-now ]]; then
      "${AIRFLOW_COMPOSE[@]}" exec -T airflow-scheduler airflow dags trigger "$OPENMETADATA_DAG" >/dev/null \
        && echo "Triggered $OPENMETADATA_DAG."
    elif [[ -n "${2:-}" ]]; then
      usage; exit 2
    fi
    show_openmetadata_status
    ;;
  glossary-certify)
    # Certify a product's tables from the glossary rules (one level, Certification.Certified),
    # with a 10-minute admin token; --dry-run prints the plan only.
    if [[ -z "${2:-}" ]]; then usage; exit 2; fi
    shift
    python3 scripts/operations/glossary-certify.py "$@"
    ;;
  stop-openmetadata)
    require_tools
    prepare_airflow_environment
    stop_openmetadata
    echo "OpenMetadata stopped and its sync paused; its database and search index (volumes openmetadata-db-data, openmetadata-search-data) were preserved."
    ;;
  airflow-status)
    require_tools
    prepare_airflow_environment
    show_airflow_status
    show_airflow_audit_export_status
    show_airflow_run_containers
    ;;
  stop-airflow)
    require_tools
    prepare_airflow_environment
    spark_runs="$(docker ps -aq --filter label=lakehouse-local.role=airflow-spark-run)"
    if [[ -n "$spark_runs" ]]; then docker rm --force $spark_runs >/dev/null; fi
    "${AIRFLOW_COMPOSE[@]}" stop "${AIRFLOW_SERVICES[@]}" airflow-init
    echo "Airflow and its Spark runs stopped; provider data, metadata volume, and Bundle checkouts were preserved."
    ;;
  stop)
    require_tools
    user_servers="$(docker ps -aq --filter label=lakehouse-local.role=jupyter-user-server)"
    if [[ -n "$user_servers" ]]; then
      # These containers have separately named home volumes; omitting -v retains user data.
      docker rm --force $user_servers >/dev/null
    fi
    # First, so it doesn't run its cycle against services that are stopping.
    if reconciler_exists; then "${RECONCILER_COMPOSE[@]}" stop polaris-group-reconciler; fi
    # The LibreChat and Metabase modules use StarRocks, Keycloak and LDAP: stop them before those.
    if [[ "$STARROCKS_ENABLED" == true ]]; then prepare_airflow_environment; stop_openmetadata; stop_librechat; stop_metabase; fi
    if [[ "$STARROCKS_ENABLED" == true ]]; then "${COMPOSE[@]}" stop starrocks-be starrocks-fe; fi
    if [[ "$JENKINS_ENABLED" == true ]]; then "${COMPOSE[@]}" stop jenkins; fi
    if [[ "$JUPYTER_ENABLED" == true ]]; then "${COMPOSE[@]}" stop jupyterhub; fi
    "${COMPOSE[@]}" stop polaris-audit-purge keycloak polaris rustfs ldap polaris-db keycloak-db
    echo "The scheduled reconciler, enabled modules and core services stopped; named volumes and RustFS objects were preserved."
    ;;
  *) usage; exit 2 ;;
esac
