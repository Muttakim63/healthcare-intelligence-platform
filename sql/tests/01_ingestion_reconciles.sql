DO $test$
DECLARE
    active_id bigint := (SELECT snapshot_id FROM meta.active_snapshot);
BEGIN
    IF active_id IS NULL OR NOT EXISTS (SELECT 1 FROM meta.snapshot_input WHERE snapshot_id = active_id) THEN
        RAISE EXCEPTION 'No active snapshot inputs';
    END IF;
    IF EXISTS (
        SELECT 1 FROM meta.v_input_reconciliation
        WHERE expected_rows <> raw_rows OR raw_rows <> staged_rows
           OR eligible_fact_rows IS DISTINCT FROM fact_rows
    ) THEN
        RAISE EXCEPTION 'Manifest, raw, typed or curated counts do not reconcile';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM meta.ingestion_run WHERE snapshot_id = active_id AND status = 'loaded'
    ) THEN
        RAISE EXCEPTION 'Active snapshot has no committed load audit';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM meta.snapshot_input AS i
        JOIN raw.cms_input AS r USING (input_id)
        WHERE i.expected_rows <> r.parsed_rows
    ) THEN
        RAISE EXCEPTION 'Stored raw input inventory disagrees with the manifest';
    END IF;
END;
$test$;
