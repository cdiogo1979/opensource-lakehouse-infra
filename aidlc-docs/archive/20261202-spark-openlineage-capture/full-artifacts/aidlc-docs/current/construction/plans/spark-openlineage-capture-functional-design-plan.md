# Functional Design Plan — `spark-openlineage-capture`

Decided under the standing instruction (recommended options):

## Q1 How the transport finds its key without other clients seeing it
A) The JVM system property `aws.sharedCredentialsFile`, set only on the Spark driver (`spark.driver.extraJavaOptions`): by the DAG factory on `spark-submit` (Airflow), and by `lakehouse_spark` before PySpark launches the JVM (Jupyter). No container-wide `AWS_SHARED_CREDENTIALS_FILE`.
B) A container environment variable
[Answer]: A. Narrower: the environment would also reach every other default-chain client in the container. Isolation is still checked live.

## Q2 Run id in the object prefix
A) Airflow: the task attempt's parent run UUID (v5); Jupyter: a new UUID per Spark session
B) The Spark application id (only known after the context starts, too late for the transport settings)
[Answer]: A

## Steps
- [x] Business logic model
- [x] Business rules
- [x] Domain entities
