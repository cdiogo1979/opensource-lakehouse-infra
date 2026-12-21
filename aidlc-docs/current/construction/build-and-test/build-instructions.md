# Build Instructions: openmetadata-ai-agents

- **No image is built.** The `agents` task runs in the pinned OpenMetadata ingestion image 2.1.1, like the other sync tasks.
- **Code reaches the containers as directory mounts:** the runner package and `infra/airflow/platform_dags/`. `librechat.yaml` is a file mount that only the task's one-off container uses, so a pull needs no restart.
- **Code-quality entry point:** the repository has no CI definition or lint configuration (no Jenkinsfile, CI workflow, ruff or flake8 configuration). The checks are therefore:
  - the tests;
  - `scripts/verify/docs-links.py`, which reported no broken links;
  - an import and configuration validation inside the ingestion image.
- **Host test environment:** Python 3.14 venv with PyYAML, cryptography, pytest, Hypothesis, tornado and PyMySQL, plus the Docker SDK for the live runner. Put the venv's `python3` first on PATH, because some tests start `python3` as a subprocess.
