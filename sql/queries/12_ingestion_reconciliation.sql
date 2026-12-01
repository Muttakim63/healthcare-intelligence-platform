-- Does every input reconcile from its pinned manifest through raw, staging and eligible fact counts?
SELECT r.input_key, r.source_name, i.source_version, i.catalog_year, i.published_on,
       r.expected_rows, r.raw_rows, r.staged_rows, r.usable_key_rows,
       r.staged_rows - r.usable_key_rows AS staged_rows_outside_usable_grain,
       r.eligible_fact_rows,
       r.usable_key_rows - r.eligible_fact_rows AS usable_rows_outside_fact_scope,
       r.fact_rows, r.raw_rows - r.expected_rows AS raw_vs_manifest_delta,
       r.staged_rows - r.raw_rows AS staging_vs_raw_delta,
       r.fact_rows - r.eligible_fact_rows AS fact_vs_eligibility_delta
FROM meta.v_input_reconciliation AS r
JOIN meta.active_snapshot AS a USING (snapshot_id)
JOIN meta.snapshot_input AS i USING (snapshot_id, input_id)
ORDER BY r.input_key;
