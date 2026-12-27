# Test results

Generated 2026-12-28 03:20 · run inside the API Docker image against PostgreSQL 16 + pgvector.

**147/147 passed** · failures: 0 · errors: 0 · skipped: 0 · total time 27.9 s

## tests.test_api  (16/16)

| Test | Result | Time |
|---|---|---|
| `test_health_and_auth` | ✅ pass | 0.31s |
| `test_upload_digital_pdf_full_cycle` | ✅ pass | 4.02s |
| `test_scanned_image_formats` | ✅ pass | 6.23s |
| `test_duplicate_invoice_detected` | ✅ pass | 0.08s |
| `test_multi_invoice_pdf_is_segmented` | ✅ pass | 0.15s |
| `test_spreadsheet_register_and_pdf_excel_cross_check` | ✅ pass | 0.42s |
| `test_pdf_excel_mismatch_is_flagged` | ✅ pass | 0.08s |
| `test_corrupted_and_unsupported_files` | ✅ pass | 0.01s |
| `test_reprocess_failed_and_single` | ✅ pass | 0.11s |
| `test_manual_correction_revalidates_and_audits` | ✅ pass | 0.06s |
| `test_search_keyword_semantic_hybrid_and_filters` | ✅ pass | 0.05s |
| `test_stats_and_export` | ✅ pass | 0.01s |
| `test_upload_limits` | ✅ pass | 0.00s |
| `test_page_image_endpoint` | ✅ pass | 0.87s |
| `test_vision_fallback_replaces_unreconciled_text_result` | ✅ pass | 1.38s |
| `test_sample_loader_queues_bundled_set` | ✅ pass | 4.85s |

## tests.test_robustness  (25/25)

| Test | Result | Time |
|---|---|---|
| `test_cross_check_copies_do_not_pile_up_and_clear_when_fixed` | ✅ pass | 0.23s |
| `test_deleting_or_reprocessing_the_other_document_clears_its_copies` | ✅ pass | 0.39s |
| `test_dismissed_issue_stays_dismissed_and_approve_works` | ✅ pass | 0.16s |
| `test_corrections_reject_nan_infinity_and_absurd_amounts` | ✅ pass | 0.08s |
| `test_bad_query_parameters_are_4xx_not_500` | ✅ pass | 0.00s |
| `test_like_wildcards_in_user_text_are_literal` | ✅ pass | 0.09s |
| `test_csv_export_has_utf8_bom_for_excel` | ✅ pass | 0.00s |
| `test_long_filenames_keep_their_extension` | ✅ pass | 0.00s |
| `test_queue_outage_marks_failed_and_retry_recovers` | ✅ pass | 0.14s |
| `test_stuck_job_can_be_reprocessed_but_a_live_one_cannot` | ✅ pass | 0.14s |
| `test_document_deleted_while_processing_stops_quietly` | ✅ pass | 0.07s |
| `test_one_failing_segment_falls_back_to_rules_instead_of_failing_the_document` | ✅ pass | 0.09s |
| `test_unexpected_provider_response_shape_becomes_llm_error` | ✅ pass | 0.00s |
| `test_local_vision_tag_routes_to_ollama_even_with_a_cloud_main_model` | ✅ pass | 0.00s |
| `test_sideways_and_upside_down_scans_are_read` | ✅ pass | 2.15s |
| `test_transparent_16bit_and_palette_images_are_not_blank` | ✅ pass | 0.12s |
| `test_only_tiff_frames_are_pages` | ✅ pass | 0.05s |
| `test_csv_wider_rows_duplicate_headers_and_row_refs` | ✅ pass | 0.01s |
| `test_us_dollar_register_dates_are_month_first` | ✅ pass | 0.00s |
| `test_invoice_title_above_the_label_and_repeated_number_pages` | ✅ pass | 0.00s |
| `test_rotated_pdf_page_text_follows_the_displayed_orientation` | ✅ pass | 0.02s |
| `test_sideways_pdf_text_reads_in_its_own_direction[90-0]` | ✅ pass | 0.00s |
| `test_sideways_pdf_text_reads_in_its_own_direction[0-90]` | ✅ pass | 0.00s |
| `test_sideways_pdf_text_reads_in_its_own_direction[180-180]` | ✅ pass | 0.00s |
| `test_sideways_pdf_text_reads_in_its_own_direction[0-270]` | ✅ pass | 0.00s |

## tests.test_security  (9/9)

| Test | Result | Time |
|---|---|---|
| `test_csv_export_neutralises_formula_injection` | ✅ pass | 0.00s |
| `test_zip_bomb_workbook_is_rejected` | ✅ pass | 0.01s |
| `test_real_workbook_still_accepted` | ✅ pass | 0.00s |
| `test_decompression_bomb_image_is_rejected` | ✅ pass | 0.06s |
| `test_huge_pdf_page_renders_at_capped_dpi` | ✅ pass | 0.00s |
| `test_rate_limiter_returns_429_after_budget` | ✅ pass | 0.00s |
| `test_production_refuses_default_api_key` | ✅ pass | 0.00s |
| `test_api_rejects_missing_key_and_sends_hardening_headers` | ✅ pass | 0.00s |
| `test_corrupt_file_reason_does_not_leak_server_paths` | ✅ pass | 0.00s |

## tests.test_units  (97/97)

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
| `test_ocr_clean_image_fast_path` | ✅ pass | 0.17s |
| `test_ocr_poor_quality_image_still_reads_key_values` | ✅ pass | 2.15s |
| `test_preprocess_deskews_and_upscales` | ✅ pass | 0.02s |
| `test_digital_pdf_uses_text_layer` | ✅ pass | 0.01s |
| `test_scanned_pdf_falls_back_to_ocr` | ✅ pass | 0.21s |
| `test_multipage_pdf_parallel` | ✅ pass | 0.00s |
| `test_multiframe_tiff` | ✅ pass | 1.20s |
| `test_corrupted_pdf_raises[%PDF-1.4\n1 0 obj garbage]` | ✅ pass | 0.00s |
| `test_corrupted_pdf_raises[%PDF-]` | ✅ pass | 0.00s |
| `test_truncated_pdf_is_handled` | ✅ pass | 0.56s |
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
| `test_parse_amount_currency_words_and_signs[USD -50.00--50.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[$-50--50.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[(USD 120)--120.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[\u221242.10--42.1]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[50.00---50.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[Tk. 5,000-5000.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[Rs.1,500.00-1500.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[5,000 Tk.-5000.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[S$ 12.30-12.3]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[1.000 \u20ac-1000.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[INV-5-5.0]` | ✅ pass | 0.00s |
| `test_parse_amount_currency_words_and_signs[Tax (10%):-10.0]` | ✅ pass | 0.00s |
| `test_regional_dollar_symbols_and_textual_dates` | ✅ pass | 0.00s |
