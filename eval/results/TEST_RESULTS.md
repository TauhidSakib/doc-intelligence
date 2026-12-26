# Test results

Generated 2026-12-26 22:25 · run inside the API Docker image against PostgreSQL 16 + pgvector.

**100/100 passed** · failures: 0 · errors: 0 · skipped: 0 · total time 14.5 s

## tests.test_api  (16/16)

| Test | Result | Time |
|---|---|---|
| `test_health_and_auth` | ✅ pass | 0.20s |
| `test_upload_digital_pdf_full_cycle` | ✅ pass | 0.62s |
| `test_scanned_image_formats` | ✅ pass | 4.11s |
| `test_duplicate_invoice_detected` | ✅ pass | 0.07s |
| `test_multi_invoice_pdf_is_segmented` | ✅ pass | 0.14s |
| `test_spreadsheet_register_and_pdf_excel_cross_check` | ✅ pass | 0.41s |
| `test_pdf_excel_mismatch_is_flagged` | ✅ pass | 0.07s |
| `test_corrupted_and_unsupported_files` | ✅ pass | 0.01s |
| `test_reprocess_failed_and_single` | ✅ pass | 0.08s |
| `test_manual_correction_revalidates_and_audits` | ✅ pass | 0.04s |
| `test_search_keyword_semantic_hybrid_and_filters` | ✅ pass | 0.04s |
| `test_stats_and_export` | ✅ pass | 0.01s |
| `test_upload_limits` | ✅ pass | 0.00s |
| `test_page_image_endpoint` | ✅ pass | 0.63s |
| `test_vision_fallback_replaces_unreconciled_text_result` | ✅ pass | 0.94s |
| `test_sample_loader_queues_bundled_set` | ✅ pass | 4.28s |

## tests.test_units  (84/84)

| Test | Result | Time |
|---|---|---|
| `test_sniff_magic_bytes[%PDF-1.7 ...-a.pdf-pdf]` | ✅ pass | 0.00s |
| `test_sniff_magic_bytes[\x89PNG\r\n\x1a\n-a.png-image]` | ✅ pass | 0.00s |
| `test_sniff_magic_bytes[\xff\xd8\xff\xe0-a.jpg-image]` | ✅ pass | 0.00s |
| `test_sniff_magic_bytes[II*\x00abcd-a.tif-image]` | ✅ pass | 0.00s |
| `test_sniff_magic_bytes[\xd0\xcf\x11\xe0\xa1\xb1-a.xls-xls]` | ✅ pass | 0.00s |
| `test_sniff_magic_bytes[a,b\n1,2-a.csv-csv]` | ✅ pass | 0.00s |
| `test_sniff_real_xlsx_and_rejects_fakes` | ✅ pass | 0.01s |
| `test_parse_amount[$1,234.50-1234.5]` | ✅ pass | 0.00s |
| `test_parse_amount[1.234,50 \u20ac-1234.5]` | ✅ pass | 0.00s |
| `test_parse_amount[BDT 5 000-5000.0]` | ✅ pass | 0.00s |
| `test_parse_amount[(120.00)--120.0]` | ✅ pass | 0.00s |
| `test_parse_amount[12,50-12.5]` | ✅ pass | 0.00s |
| `test_parse_amount[1,234-1234.0]` | ✅ pass | 0.00s |
| `test_parse_amount[\xa30.00-0.0]` | ✅ pass | 0.00s |
| `test_parse_amount[abc-None]` | ✅ pass | 0.00s |
| `test_parse_amount[None-None]` | ✅ pass | 0.00s |
| `test_parse_amount[99.9-99.9]` | ✅ pass | 0.00s |
| `test_parse_amount[1.234.567-1234567.0]` | ✅ pass | 0.00s |
| `test_parse_date[2026-03-14-False-expected0-False]` | ✅ pass | 0.00s |
| `test_parse_date[14/03/2026-False-expected1-False]` | ✅ pass | 0.00s |
| `test_parse_date[03/14/2026-True-expected2-False]` | ✅ pass | 0.00s |
| `test_parse_date[March 14, 2026-False-expected3-False]` | ✅ pass | 0.00s |
| `test_parse_date[14 Mar 2026-False-expected4-False]` | ✅ pass | 0.00s |
| `test_parse_date[05/06/2026-False-expected5-True]` | ✅ pass | 0.00s |
| `test_parse_date[05/06/2026-True-expected6-True]` | ✅ pass | 0.00s |
| `test_parse_date[31st January 2025-False-expected7-False]` | ✅ pass | 0.00s |
| `test_parse_date[46000-False-expected8-False]` | ✅ pass | 0.00s |
| `test_parse_date[not a date-False-None-False]` | ✅ pass | 0.00s |
| `test_invoice_number_normalisation` | ✅ pass | 0.00s |
| `test_xlsx_multiple_sheets_and_line_items_join` | ✅ pass | 0.01s |
| `test_xls_legacy_format` | ✅ pass | 0.00s |
| `test_messy_csv_semicolons_decimal_comma_title_row` | ✅ pass | 0.00s |
| `test_column_mapping_fuzzy` | ✅ pass | 0.00s |
| `test_corrupt_spreadsheets_raise[-csv]` | ✅ pass | 0.00s |
| `test_corrupt_spreadsheets_raise[not excel-xlsx]` | ✅ pass | 0.00s |
| `test_corrupt_spreadsheets_raise[\xd0\xcf\x11\xe0broken-xls]` | ✅ pass | 0.00s |
| `test_ocr_clean_image_fast_path` | ✅ pass | 0.15s |
| `test_ocr_poor_quality_image_still_reads_key_values` | ✅ pass | 1.05s |
| `test_preprocess_deskews_and_upscales` | ✅ pass | 0.02s |
| `test_digital_pdf_uses_text_layer` | ✅ pass | 0.01s |
| `test_scanned_pdf_falls_back_to_ocr` | ✅ pass | 0.21s |
| `test_multipage_pdf_parallel` | ✅ pass | 0.00s |
| `test_multiframe_tiff` | ✅ pass | 0.73s |
| `test_corrupted_pdf_raises[%PDF-1.4\n1 0 obj garbage]` | ✅ pass | 0.00s |
| `test_corrupted_pdf_raises[%PDF-]` | ✅ pass | 0.00s |
| `test_truncated_pdf_is_handled` | ✅ pass | 0.37s |
| `test_garbage_image_raises` | ✅ pass | 0.00s |
| `test_segmentation_splits_batch_and_keeps_continuations` | ✅ pass | 0.00s |
| `test_segmentation_cover_page_is_not_invoice` | ✅ pass | 0.00s |
| `test_extraction_normalises_and_scores` | ✅ pass | 0.00s |
| `test_hallucinated_values_are_removed` | ✅ pass | 0.00s |
| `test_missing_values_stay_null` | ✅ pass | 0.00s |
| `test_llm_outage_falls_back_to_rules` | ✅ pass | 0.00s |
| `test_rules_extractor_on_its_own` | ✅ pass | 0.00s |
| `test_schema_puts_line_items_before_totals` | ✅ pass | 0.00s |
| `test_valid_invoice_has_no_errors` | ✅ pass | 0.00s |
| `test_validation_rules[kw0-TOTAL_MISMATCH]` | ✅ pass | 0.00s |
| `test_validation_rules[kw1-MISSING_FIELD]` | ✅ pass | 0.00s |
| `test_validation_rules[kw2-MISSING_FIELD]` | ✅ pass | 0.00s |
| `test_validation_rules[kw3-LINE_ITEM_MATH]` | ✅ pass | 0.00s |
| `test_validation_rules[kw4-LINE_ITEMS_SUM_MISMATCH]` | ✅ pass | 0.00s |
| `test_validation_rules[kw5-NEGATIVE_AMOUNT]` | ✅ pass | 0.00s |
| `test_validation_rules[kw6-UNUSUAL_TAX_RATE]` | ✅ pass | 0.00s |
| `test_validation_rules[kw7-FUTURE_DATE]` | ✅ pass | 0.00s |
| `test_validation_rules[kw8-NO_LINE_ITEMS]` | ✅ pass | 0.00s |
| `test_rounding_tolerance` | ✅ pass | 0.00s |
| `test_low_confidence_triggers_review` | ✅ pass | 0.00s |
| `test_cross_verify_pdf_pdf_and_pdf_excel` | ✅ pass | 0.00s |
| `test_numeric_ocr_confusions_repaired_only_in_amounts` | ✅ pass | 0.00s |
| `test_self_correction_retry_used_when_totals_do_not_reconcile` | ✅ pass | 0.00s |
| `test_no_retry_when_consistent` | ✅ pass | 0.00s |
| `test_line_item_math_suggests_quantity` | ✅ pass | 0.00s |
| `test_truncated_invoice_number_snapped_to_printed_token` | ✅ pass | 0.00s |
| `test_substring_invoice_number_not_accepted_as_grounded` | ✅ pass | 0.00s |
| `test_misread_line_amount_recovered_only_when_subtotal_verifies` | ✅ pass | 0.00s |
| `test_dates_with_spaces_dropped_by_ocr` | ✅ pass | 0.00s |
| `test_invoice_number_grounding_with_dot_separators` | ✅ pass | 0.00s |
| `test_semicolon_thousands_separator_repaired` | ✅ pass | 0.00s |
| `test_subtotal_derived_only_when_printed` | ✅ pass | 0.00s |
| `test_document_lock_blocks_duplicate_delivery` | ✅ pass | 0.00s |
| `test_vision_model_can_name_another_provider` | ✅ pass | 0.00s |
| `test_unreadable_quantity_recomputed_only_when_whole` | ✅ pass | 0.00s |
| `test_retry_that_drops_a_value_cannot_hide_a_mismatch` | ✅ pass | 0.00s |
| `test_wrong_printed_line_amount_on_digital_pdf_is_flagged_not_fixed` | ✅ pass | 0.00s |
