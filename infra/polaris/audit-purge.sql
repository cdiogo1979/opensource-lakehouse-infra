-- Polaris audit purge (intent 20261126-polaris-audit-capture, F7, BR-14 to BR-16).
-- Run by audit-purge.sh as polaris_audit_purge over TLS: deletes rows whose timestamp_ms is
-- older than :retention_days days at the start of the run, in batches of :batch_size rows,
-- at most :max_batches batches per table, and prints one line of counts (no data).

\set ON_ERROR_STOP on

SELECT (extract(epoch FROM now() - make_interval(days => :retention_days)) * 1000)::bigint AS cutoff \gset
-- The DO block can't read psql variables: pass them as session settings.
SET purge.cutoff = :'cutoff';
SET purge.batch_size = :'batch_size';
SET purge.max_batches = :'max_batches';

CREATE TEMPORARY TABLE purge_counts (source text, deleted bigint) ON COMMIT PRESERVE ROWS;

DO $purge$
DECLARE
    source text;
    batch bigint;
    total bigint;
    batches integer;
BEGIN
    FOREACH source IN ARRAY ARRAY['events', 'scan_metrics_report', 'commit_metrics_report'] LOOP
        total := 0;
        batches := 0;
        LOOP
            EXECUTE format(
                'DELETE FROM polaris_schema.%I WHERE ctid IN (SELECT ctid FROM polaris_schema.%I WHERE timestamp_ms < $1 LIMIT $2)',
                source, source)
            USING current_setting('purge.cutoff')::bigint, current_setting('purge.batch_size')::bigint;
            GET DIAGNOSTICS batch = ROW_COUNT;
            total := total + batch;
            batches := batches + 1;
            EXIT WHEN batch < current_setting('purge.batch_size')::bigint
                   OR batches >= current_setting('purge.max_batches')::integer;
        END LOOP;
        INSERT INTO purge_counts VALUES (source, total);
    END LOOP;
END
$purge$;

SELECT 'purge: events=' || (SELECT deleted FROM purge_counts WHERE source = 'events')
    || ' scan_reports=' || (SELECT deleted FROM purge_counts WHERE source = 'scan_metrics_report')
    || ' commit_reports=' || (SELECT deleted FROM purge_counts WHERE source = 'commit_metrics_report')
    || ' cutoff=' || to_char(to_timestamp(:cutoff / 1000.0) AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS result;
