# Architecture decisions

| ID | Decision | Rationale and consequence |
| --- | --- | --- |
| 001 | Public CMS releases are the sole evidence for published findings. Explicitly labeled synthetic inputs live in unit tests. | Every result must trace back to an identifiable source release and file hash. |
| 002 | Start with the Hospital Provider Cost Report public-use extract. | The extract provides named fields for the initial KPIs. Full HCRIS worksheets can be evaluated if a later KPI needs additional fields. |
| 003 | Preserve source records and select a declared release set per publication. | Restatements are auditable. Within a pinned release set, prefer authoritative status or revision ordering where documented. Record selection decisions. Quarantine unresolved conflicts and review overlapping periods separately. |
| 004 | Separate fiscal and quality facts by their source grain. | Prevents multiplying annual financial measures across quality measures and dates. Each fact retains its own time axis. |
| 005 | Use PostgreSQL locally and dbt Core for warehouse transforms. | SQL, dbt assertions and provenance tables can be reviewed in Git. |
| 006 | Deliver the public dashboard in Tableau with portable Hyper extracts. | The packaged workbook opens without PostgreSQL and retains typed inputs for each analytical grain. |
| 007 | Treat statistical work as observational. | Report scope, missingness and confounding. Associations alone cannot establish causality. |
| 008 | Resolve direct file URLs through CMS metadata and pin original-byte hashes. | Complete files and the catalogs that identify them are available for audit. Replays use local artifacts and verify inventory and content. |
| 009 | Retain the original cost-report period and require authoritative revision evidence for conflicting filings. | The public extract supports exact-copy collapse and distinct fiscal periods. Conflicting period keys are held for review until full HCRIS filing metadata is available. |
| 010 | Combine cost report finance and utilization at the selected filing grain. Keep quality at facility, measure and exact window. | Measures from one cost filing support cost and activity ratios without fact joins. A role-specific period key and an explicit active snapshot constrain date alignment and release selection. |
| 011 | Store original header-keyed CMS text in raw JSONB and type a snapshot-specific staging copy. | New columns stay auditable and established types remain stable. Keys and row lineage connect original records to facts. Reuse content-identified raw objects across snapshots. |
