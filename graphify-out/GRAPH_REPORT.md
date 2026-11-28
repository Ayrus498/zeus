# Graph Report - zeus  (2026-11-29)

## Corpus Check
- 298 files · ~195,806 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 8 file(s) not represented in the graph (top: (none) 4, .ini 1, .desktop 1)

## Summary
- 3244 nodes · 8375 edges · 159 communities (106 shown, 53 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 558 edges (avg confidence: 0.87)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- E2E Test Harness
- CLI Argument Parsing
- UI Layout Primitives
- CLI Agent Session
- Models Arena UI
- Reset and Maintenance API
- CLI Info Commands
- Auto Model Router
- Permission Mode UI
- Packaging and Versioning Tests
- Document Conversion
- Arena and File Tree UI
- Engine State API
- FastAPI App Composition
- Maintainer Script Tests
- Docs, MCP and E2E Agent
- Live Preview and Console
- Projects and Changes API
- Terminal Full-Screen UI
- Terminal Choosers
- llama.cpp Provider Config
- llama-server Finder
- CLI Help and Context Views
- Code and Diff Rendering
- Model Info and Quantization
- Button and Dialog Widgets
- Select and Markdown UI
- Agent Engine Loop
- llama.cpp Model Storage
- Tool Call Parsing
- Community 30
- Community 31
- Community 32
- Community 33
- Community 34
- Community 35
- Community 36
- Community 37
- Community 38
- Community 39
- Community 40
- Community 41
- Community 42
- Community 43
- Community 44
- Community 45
- Community 46
- Community 47
- Community 48
- Community 49
- Community 50
- Community 51
- Community 52
- Community 53
- Community 54
- Community 55
- Community 56
- Community 57
- Community 58
- Community 59
- Community 60
- Community 61
- Community 62
- Community 63
- Community 64
- Community 65
- Community 66
- Community 67
- Community 68
- Community 69
- Community 70
- Community 71
- Community 72
- Community 73
- Community 74
- Community 75
- Community 76
- Community 77
- Community 78
- Community 79
- Community 80
- Community 81
- Community 82
- Community 83
- Community 84
- Community 85
- Community 86
- Community 87
- Community 88
- Community 89
- Community 90
- Community 91
- Community 92
- Community 93
- Community 94
- Community 95
- Community 96
- Community 97
- Community 98
- Community 99
- Community 100
- Community 101
- Community 102
- Community 103
- Community 104
- Community 105
- Community 106
- Community 107
- Community 108
- Community 109
- Community 110
- Community 111
- Community 112
- Community 113
- Community 114
- Community 115
- Community 116
- Community 117
- Community 118
- Community 120
- Community 121
- Community 122
- Community 123
- Community 124
- Community 127
- Community 128
- Community 129
- Community 132
- Community 135
- Community 158

## God Nodes (most connected - your core abstractions)
1. `useApp` - 92 edges
2. `Cli` - 89 edges
3. `State` - 75 edges
4. `cn()` - 72 edges
5. `ToolEngine` - 64 edges
6. `Database` - 63 edges
7. `AgentEngine` - 60 edges
8. `LlamaCppProvider` - 60 edges
9. `Button` - 57 edges
10. `SessionManager` - 47 edges

## Surprising Connections (you probably didn't know these)
- `deco()` --indirect_call--> `layer()`  [INFERRED]
  scripts/e2e/framework.py → backend/tests/modelconnectors/test_ollamastore.py
- `Acceptance criteria (todo.py, todos.json, test_todo.py, README)` --conceptually_related_to--> `Missions`  [INFERRED]
  docs/examples/mission-example.md → README.md
- `test_llamacpp_menu_has_download_search_and_uninstall()` --uses--> `Cli`  [INFERRED]
  backend/tests/cli/test_cli_engines.py → backend/app/cli/app.py
- `test_llamacpp_menu_has_the_found_programs_chooser()` --uses--> `Cli`  [INFERRED]
  backend/tests/cli/test_cli_engines.py → backend/app/cli/app.py
- `test_new_commands_are_registered_with_handlers()` --uses--> `Cli`  [INFERRED]
  backend/tests/cli/test_cli_engines.py → backend/app/cli/app.py

## Import Cycles
- 1-file cycle: `src-tauri/src/lib.rs -> src-tauri/src/lib.rs`

## Hyperedges (group relationships)
- **Backend requirements files** — backend_requirements, backend_requirements_dev, backend_requirements_docs [EXTRACTED 1.00]
- **Mission feature across docs** — readme_missions, development_status_mission_loop, docs_examples_mission_example [INFERRED 0.85]
- **Multi-agent development documents** — docs_agentic_readme, docs_agentic_orchestration, docs_agentic_requirements, docs_agentic_design, docs_agentic_development, docs_agentic_testing [EXTRACTED 1.00]
- **Optimization plan workstreams** — docs_optimization_plan_cli_god_class, docs_optimization_plan_defer_docs_stack, docs_optimization_plan_lazy_monaco, docs_optimization_plan_makefile, docs_optimization_plan_ci_lockfile [EXTRACTED 1.00]

## Communities (159 total, 53 thin omitted)

### Community 0 - "E2E Test Harness"
Cohesion: 0.05
Nodes (51): version(), cli_best(), cli_continue(), cli_continue_chat(), cli_engine_menu(), cli_help(), cli_memory(), cli_ollama() (+43 more)

### Community 1 - "CLI Argument Parsing"
Cohesion: 0.03
Nodes (50): build_parser(), main(), parse_ctx_arg(), SlashCompleter, banner(), user_card(), filter_options(), parse_ctx() (+42 more)

### Community 2 - "UI Layout Primitives"
Cohesion: 0.05
Nodes (46): frontend/index.html (UI entry page), Resizer(), clamp(), onPointerDown(), move(), usePaneWidth(), useWindowWidth(), EngineHelp() (+38 more)

### Community 3 - "CLI Agent Session"
Cohesion: 0.06
Nodes (11): amain(), Cli, print_mode(), resolve_dir(), ApiError, engine_of(), options(), status_hint() (+3 more)

### Community 4 - "Models Arena UI"
Cohesion: 0.06
Nodes (63): CopyButton(), copyText(), ArenaFamilySection(), ArenaPanel(), err(), FitChip(), HardwareCard(), ModelRow() (+55 more)

### Community 5 - "Reset and Maintenance API"
Cohesion: 0.06
Nodes (54): router(), require_local_caller(), reset_everything(), reset_locations(), reset_preview(), has_anything(), main(), mb() (+46 more)

### Community 6 - "CLI Info Commands"
Cohesion: 0.06
Nodes (26): stop_backend(), meter(), catalog_options(), group_of(), installed_options(), is_embedding(), norm(), parse_answer() (+18 more)

### Community 7 - "Auto Model Router"
Cohesion: 0.06
Nodes (37): AutoRouter, build_profile(), Choice, classify(), decide(), family_of(), Intent, _params_b() (+29 more)

### Community 8 - "Permission Mode UI"
Cohesion: 0.05
Nodes (28): Cmd(), SetupGuide(), ACTION_LABEL, MODE_LABEL, PermissionModeSelector(), ProjectsSidebar(), WelcomeScreen(), PermInfo (+20 more)

### Community 9 - "Packaging and Versioning Tests"
Cohesion: 0.06
Nodes (36): _cargo_packages(), deb(), pub(), run(), test_a_failed_tagged_build_restores_the_previous_version(), test_a_plain_build_with_drifted_files_is_refused_before_anything_is_built(), test_an_archived_name_is_never_replaced(), test_bump() (+28 more)

### Community 10 - "Document Conversion"
Cohesion: 0.06
Nodes (36): router(), convert_file(), convert_formats(), convert_install(), convert_bytes(), ConvertError, info(), install() (+28 more)

### Community 11 - "Arena and File Tree UI"
Cohesion: 0.06
Nodes (48): CTXS, LEVEL, SOURCE, BADGE, ROLE_HINT, ROLE_LABEL, RoleRow(), WS (+40 more)

### Community 12 - "Engine State API"
Cohesion: 0.05
Nodes (26): router(), engine_or_400(), engine_status(), get_engines(), llama_overview(), llamacpp_config(), llamacpp_delete(), llamacpp_overview() (+18 more)

### Community 13 - "FastAPI App Composition"
Cohesion: 0.07
Nodes (19): main(), AddProject, CreateProject, EngineReq, KitItemIn, LlamaDownload, LlamaModelReq, MemoryBody (+11 more)

### Community 14 - "Maintainer Script Tests"
Cohesion: 0.07
Nodes (22): Box, box(), has_data(), test_a_failing_cleanup_never_fails_the_removal(), test_a_full_purge_leaves_no_zeus_agent_folders(), test_a_user_can_opt_out_with_a_keep_file(), test_postrm_does_nothing_except_on_purge(), test_purge_removes_the_downloaded_models_of_every_user_and_only_those() (+14 more)

### Community 15 - "Docs, MCP and E2E Agent"
Cohesion: 0.06
Nodes (50): e2e-tester agent, End-to-end suite (scripts/e2e/run.py), MCP planning README, MCP client (stdio then HTTP), planned, Tool source hook in ToolEngine, toolchain/engine.py (built-in tools), backend/requirements.txt (runtime deps), backend/requirements-dev.txt (test deps) (+42 more)

### Community 16 - "Live Preview and Console"
Cohesion: 0.09
Nodes (8): preview_text(), clip(), permission_panel(), Renderer, tool_summary(), test_renderer_errors_and_mission(), test_renderer_ui_mode_previews_while_streaming_then_commits_one_card(), test_tool_summary_and_permission_panel()

### Community 17 - "Projects and Changes API"
Cohesion: 0.08
Nodes (29): router(), change_diff(), changes(), get_permissions(), git_status(), open_project(), read_file(), remove_project() (+21 more)

### Community 18 - "Terminal Full-Screen UI"
Cohesion: 0.07
Nodes (4): _Dialog, FullUI, _line(), _LogControl

### Community 19 - "Terminal Choosers"
Cohesion: 0.07
Nodes (8): ask_text(), choose(), confirm(), _DirCompleter, render(), _State, detect_color_system(), LogSink

### Community 20 - "llama.cpp Provider Config"
Cohesion: 0.09
Nodes (26): LlamaCppError, api(), api(), hf_entry(), _home(), mock_hf(), ollama_store(), prov() (+18 more)

### Community 21 - "llama-server Finder"
Cohesion: 0.08
Nodes (24): test_unknown_model_and_missing_binary_give_actionable_errors(), found_by_scan(), home(), program(), prov(), script(), test_a_failed_search_is_repeated_soon_but_not_on_every_call(), test_a_genuine_install_is_accepted_and_the_look_alikes_are_not() (+16 more)

### Community 22 - "CLI Help and Context Views"
Cohesion: 0.07
Nodes (26): help_screen(), compact_result(), context_view(), memory_view(), summary_view(), FakeApi, make(), sess() (+18 more)

### Community 23 - "Code and Diff Rendering"
Cohesion: 0.09
Nodes (32): CodeBox(), DiffView(), COMPONENTS, Pre(), REHYPE, REMARK, StreamingContext, Item (+24 more)

### Community 24 - "Model Info and Quantization"
Cohesion: 0.09
Nodes (25): describe(), quantization_of(), managed_dir(), make_gguf(), test_deleting_a_download_removes_the_file_and_a_split_model_goes_whole(), test_the_delete_time_check_refuses_anything_outside_the_cache_it_belongs_to(), _data_dir(), _hf_mock() (+17 more)

### Community 25 - "Button and Dialog Widgets"
Cohesion: 0.16
Nodes (22): Button, ButtonProps, variants, ConfirmDialog(), ConfirmRequest, Dialog(), KitDialog(), reload() (+14 more)

### Community 26 - "Select and Markdown UI"
Cohesion: 0.12
Nodes (28): collect(), Opt, Select(), Markdown, FALLBACK_EXT, PromptInput(), attach(), pickCommand() (+20 more)

### Community 27 - "Agent Engine Loop"
Cohesion: 0.09
Nodes (15): AgentEngine, est_tokens(), plan_context(), boundary(), chunks(), _clip(), needs_compaction(), prompt() (+7 more)

### Community 28 - "llama.cpp Model Storage"
Cohesion: 0.10
Nodes (9): _alive(), default_model_dirs(), LlamaCppProvider, test_the_loaded_model_is_unloaded_before_it_is_deleted(), test_a_dead_server_is_restarted(), test_per_model_settings_override_the_defaults(), test_startup_failure_reports_the_server_log(), test_status_reports_version_devices_and_missing_binary() (+1 more)

### Community 29 - "Tool Call Parsing"
Cohesion: 0.10
Nodes (24): _coerce(), extract_tool_calls(), lenient_file_call(), looks_like_tool_attempt(), _normalize(), parse_text_tool_calls(), _unescape(), _xml_calls() (+16 more)

### Community 30 - "Community 30"
Cohesion: 0.06
Nodes (35): app, security, windows, build, devUrl, frontendDist, bundle, active (+27 more)

### Community 31 - "Community 31"
Cohesion: 0.10
Nodes (6): is_chitchat(), parts(), classify_command(), is_blocked(), PermissionError_, truncate()

### Community 32 - "Community 32"
Cohesion: 0.11
Nodes (17): about(), cpu_info(), gpu_list(), lspci_gpus(), memory_info(), os_name(), _amd(), _meminfo() (+9 more)

### Community 33 - "Community 33"
Cohesion: 0.13
Nodes (3): Database, now(), ProjectError

### Community 34 - "Community 34"
Cohesion: 0.11
Nodes (19): ApiContext, router(), make_ctx(), ask_workspace(), start_mission(), start_run(), with_skill(), ws_session() (+11 more)

### Community 35 - "Community 35"
Cohesion: 0.12
Nodes (27): ExternalLink(), Chip(), DownloadTab(), open(), pull(), EngineTab(), save(), err() (+19 more)

### Community 36 - "Community 36"
Cohesion: 0.08
Nodes (18): add(), convo(), FakeProvider, rows(), Scripted, setup(), test_a_short_conversation_is_never_summarised(), test_boundary_is_a_user_message_and_keeps_the_last_turns() (+10 more)

### Community 37 - "Community 37"
Cohesion: 0.23
Nodes (29): apt_candidate(), apt_update_once(), collect_missing_apt(), die(), download(), err(), first_version(), have() (+21 more)

### Community 39 - "Community 39"
Cohesion: 0.11
Nodes (9): ConnectorError, OllamaError, context_warning(), kv_bytes_per_token(), system_memory(), connectors(), test_errors_share_one_neutral_base_and_do_not_depend_on_each_other(), test_every_connector_offers_the_methods_of_the_contract() (+1 more)

### Community 40 - "Community 40"
Cohesion: 0.11
Nodes (17): build_prefs(), _family(), parse_parameters(), Prefs, prepare_messages(), strip_think(), text_tool_protocol(), Capture (+9 more)

### Community 41 - "Community 41"
Cohesion: 0.09
Nodes (12): create_app(), describe_ps(), processor_label(), _first_event(), _mission_session(), test_database_recreated_if_data_dir_deleted(), test_mission_attachment_is_validated(), test_mission_needs_a_model() (+4 more)

### Community 42 - "Community 42"
Cohesion: 0.21
Nodes (21): call(), make(), t_count(), test_accepted_in_first_round(), test_action_nudges_are_capped_and_not_used_for_plain_chat(), test_confirmation_run_is_skipped_without_a_tests_criterion_and_respects_permissions(), test_document_without_criteria_gets_them_extracted(), test_extraction_failure_falls_back_to_one_criterion() (+13 more)

### Community 43 - "Community 43"
Cohesion: 0.12
Nodes (13): a(), Backend, BACKEND_ADDR, backend_command(), backend_listening(), code_launcher(), detach_wanted(), detaches_only_from_a_terminal_in_a_release_build() (+5 more)

### Community 44 - "Community 44"
Cohesion: 0.13
Nodes (15): _ext_fits(), find_printed_file(), find_printed_files(), _sniff(), Scripted, test_does_not_guess_when_unclear(), test_engine_saves_printed_file_through_normal_approval(), test_finds_the_printed_file() (+7 more)

### Community 45 - "Community 45"
Cohesion: 0.16
Nodes (18): router(), add_memory_note(), compact_session(), get_memory(), put_memory(), reset_summary(), session_and_project(), session_context() (+10 more)

### Community 46 - "Community 46"
Cohesion: 0.15
Nodes (9): DownloadManager, FakeProvider, row(), settle(), test_download_cancel_and_dedupe(), test_download_error_is_stored(), test_download_success_aggregates_layers(), test_interrupted_downloads_marked_on_startup() (+1 more)

### Community 47 - "Community 47"
Cohesion: 0.14
Nodes (8): default_roots(), discover(), has_llama_siblings(), is_executable_elf(), is_genuine(), is_ollama_path(), label(), scan()

### Community 48 - "Community 48"
Cohesion: 0.14
Nodes (13): build_evidence(), build_task(), _fence(), hard_checks(), MissionRunner, parse_mission_md(), Parsed, referenced_files() (+5 more)

### Community 49 - "Community 49"
Cohesion: 0.16
Nodes (5): ToolEngine, unified_diff(), test_context_raise_is_announced_once_per_window_size(), test_the_agent_depends_on_the_contract_not_on_a_particular_engine(), chat_stream()

### Community 50 - "Community 50"
Cohesion: 0.21
Nodes (18): delete(), get_agent(), KitError, list_agents(), list_skills(), save(), test_a_file_without_a_header_is_all_instructions(), test_a_project_entry_overrides_the_user_one_with_the_same_name() (+10 more)

### Community 51 - "Community 51"
Cohesion: 0.21
Nodes (15): AgentSpec, make_spec(), ollama_tools(), persona(), skills_note(), call(), Prov, run() (+7 more)

### Community 52 - "Community 52"
Cohesion: 0.15
Nodes (13): ollama_library_list(), ollama_library_search(), _badges(), count(), _entry(), fetch_library(), _get(), parse_library() (+5 more)

### Community 53 - "Community 53"
Cohesion: 0.16
Nodes (14): validate_args(), make_client(), proj(), seed(), test_agent_tools_cannot_write_into_zeus_folder(), test_database_deleted_while_running_is_repopulated_from_zeus_files(), test_deleting_a_session_removes_its_file_for_good(), test_full_restore_after_losing_the_database() (+6 more)

### Community 54 - "Community 54"
Cohesion: 0.19
Nodes (15): call(), run(), Spy, test_a_greeting_is_answered_without_tools(), test_a_model_stuck_in_a_loop_gets_one_chance_to_answer_in_words(), test_a_model_that_answers_hi_with_a_tool_call_does_not_get_it_executed(), test_a_real_request_still_gets_its_tools(), test_a_turn_with_tools_still_gets_the_full_instructions() (+7 more)

### Community 55 - "Community 55"
Cohesion: 0.16
Nodes (13): project(), run_prompt(), test_a_prompt_runs_on_llama_cpp_and_streams_the_answer(), test_auto_mode_is_not_available_with_llama_cpp(), test_hugging_face_listing_and_download_endpoints(), test_new_sessions_use_the_default_engine_and_its_last_model(), test_session_files_keep_their_engine(), test_state_endpoint_resolves_what_can_be_resumed() (+5 more)

### Community 56 - "Community 56"
Cohesion: 0.16
Nodes (14): Props, Sparkline(), Gauge(), LiveMetrics(), LoadedCard(), pct(), series(), until() (+6 more)

### Community 57 - "Community 57"
Cohesion: 0.15
Nodes (12): router(), ollama_delete(), ollama_overview(), ollama_pull(), ollama_status(), ollama_unload(), valid_model(), router() (+4 more)

### Community 58 - "Community 58"
Cohesion: 0.22
Nodes (14): _name(), scan(), store_dirs(), layer(), store(), test_a_blob_that_is_a_link_to_somewhere_else_is_refused(), test_a_malformed_digest_never_reaches_the_file_system(), test_a_vision_projector_layer_is_noted_but_is_never_the_model() (+6 more)

### Community 59 - "Community 59"
Cohesion: 0.19
Nodes (15): read_chats(), _requests(), test_a_response_ends_with_exactly_one_final_chunk_and_each_tool_call_appears_once(), test_a_second_rejection_is_reported_not_retried_forever(), test_a_template_that_rejects_the_system_role_is_retried_once_with_it_folded_in(), test_a_text_protocol_model_with_a_strict_template_completes_a_tool_conversation(), test_an_error_that_is_not_about_the_template_is_not_retried(), test_chat_stream_starts_the_server_and_streams_text() (+7 more)

### Community 61 - "Community 61"
Cohesion: 0.14
Nodes (9): FakeDB, _mock(), test_delete_endpoint(), boom(), fake_delete(), test_delete_refused_while_downloading(), test_fetch_404_and_bad_family(), test_fetch_live_then_cache_then_offline_fallback() (+1 more)

### Community 63 - "Community 63"
Cohesion: 0.16
Nodes (8): graph(), imports_of(), modules(), package_of(), test_connectors_do_not_import_each_other(), test_packages_only_import_what_the_layering_allows(), test_there_are_no_dependency_cycles_between_packages(), visit()

### Community 64 - "Community 64"
Cohesion: 0.26
Nodes (8): GGUFError, _read(), read_header(), _skip_string(), _string(), _value(), _kv(), _s()

### Community 65 - "Community 65"
Cohesion: 0.17
Nodes (11): _big_list(), FakeDB, _mock(), test_count_understands_pull_counts(), test_fetch_library_live_then_cache_then_offline_copy(), down(), ok(), test_fetch_library_rejects_a_page_it_cannot_read() (+3 more)

### Community 66 - "Community 66"
Cohesion: 0.11
Nodes (18): dependencies, class-variance-authority@^0.7.1, highlight.js@^11.12.0, lucide-react@^1.73.0, @radix-ui/react-dialog@^1.3.1, @radix-ui/react-slot@^1.5.0, react@^19.3.1, react-dom@^19.3.1 (+10 more)

### Community 67 - "Community 67"
Cohesion: 0.15
Nodes (10): ollama_library(), _clean(), fetch(), page_url(), parse(), test_api_endpoints_and_namespaced_details(), fake_fetch(), test_details_page_url_for_library_and_community_models() (+2 more)

### Community 68 - "Community 68"
Cohesion: 0.12
Nodes (10): flatten_messages(), build(), parse_arguments(), _TemplateRejected, to_openai_messages(), test_flatten_handles_a_conversation_that_starts_with_a_system_prompt_only(), test_flatten_merges_neighbours_names_empty_turns_and_keeps_or_folds_the_system_prompt(), test_flatten_turns_a_tool_conversation_into_alternating_plain_turns() (+2 more)

### Community 69 - "Community 69"
Cohesion: 0.17
Nodes (5): Runner, RunResult, shim_dir(), test_cancel(), test_streams_both()

### Community 71 - "Community 71"
Cohesion: 0.28
Nodes (6): SessionManager, test_loop_executes_tools_then_finishes(), test_engine_routes_per_prompt_and_disables_tools_for_reasoning_only(), test_evidence_lists_deleted_and_missing_files(), test_a_failed_summary_never_breaks_the_run(), test_a_run_summarises_automatically_when_the_window_fills_and_resumes_with_it()

### Community 72 - "Community 72"
Cohesion: 0.21
Nodes (14): Design (agentic), Detached launch with setsid (D7, detach_wanted), WebSocket session protocol, Development (agentic), Code ownership by agent, Agent orchestration, Agent roster A0 to A10, Human approval points (+6 more)

### Community 73 - "Community 73"
Cohesion: 0.20
Nodes (3): ScrollEl, StickScroll, box()

### Community 75 - "Community 75"
Cohesion: 0.17
Nodes (9): fetch(), _hf(), is_moe(), kv_gb(), load_snapshot(), normalize(), quality_loss(), test_best_render_shows_hardware_best_model_and_attribution() (+1 more)

### Community 76 - "Community 76"
Cohesion: 0.13
Nodes (14): compilerOptions, isolatedModules, jsx, lib, module, moduleResolution, noEmit, noUnusedLocals (+6 more)

### Community 77 - "Community 77"
Cohesion: 0.20
Nodes (4): listening(), start_backend(), _free_port(), free_port()

### Community 78 - "Community 78"
Cohesion: 0.21
Nodes (8): simulate(), verdict(), test_api_overview_detail_family_and_validation(), test_memory_model_matches_the_published_formula(), test_placement_gpu_split_cpu_no(), test_speed_is_bandwidth_over_bytes_read_and_moe_reads_only_active_weights(), test_unknown_gpu_bandwidth_still_gives_fit_but_no_gpu_speed(), test_verdict_levels()

### Community 79 - "Community 79"
Cohesion: 0.26
Nodes (9): _check(), _entry(), _merged(), parse(), _read(), render(), root(), _scan() (+1 more)

### Community 80 - "Community 80"
Cohesion: 0.15
Nodes (12): clsx@^2.1.1, tailwind-merge@^3.7.0, zustand@^5.1.0, name, overrides, dompurify, private, type (+4 more)

### Community 81 - "Community 81"
Cohesion: 0.26
Nodes (7): file_options(), looks_like_repo(), search_options(), short(), summary(), test_llama_model_helpers_for_the_terminal(), test_only_what_zeus_agent_may_delete_is_offered_for_uninstall()

### Community 82 - "Community 82"
Cohesion: 0.29
Nodes (5): _int(), sanitize(), StateStore, _text(), test_state_file_is_treated_as_untrusted_input()

### Community 83 - "Community 83"
Cohesion: 0.18
Nodes (11): Packaging and release design (.deb), Release checklist, FR-09 Document attachments, Document conversion (MarkItDown worker), Frontend 3.6 MB main JS chunk, CI workflow and hashed lockfile, Defer the document stack (requirements-docs.txt), Lazy Monaco editor and language allowlist (+3 more)

### Community 84 - "Community 84"
Cohesion: 0.17
Nodes (12): devDependencies, tailwindcss@^4.3.5, @tauri-apps/cli@^2.12.4, @types/react@^19.3.0, @types/react-dom@^19.3.0, typescript@^7.0.2, vitest@^5.1.0, tailwindcss (+4 more)

### Community 86 - "Community 86"
Cohesion: 0.18
Nodes (3): _lib(), test_live_refresh_is_validated_and_cached(), test_refresh_failure_falls_back_to_the_bundled_snapshot()

### Community 87 - "Community 87"
Cohesion: 0.20
Nodes (10): Engines registry and ProviderProxy (Ollama and llama.cpp), llama-server finder, Ollama models loaded in llama.cpp mode (read-only store), state.json pointer (zeus --cli --continue), zeus --cli terminal UI and command reference, Fold and unfold prompts, /shell command output box, Cli god class split into cli/commands (+2 more)

### Community 88 - "Community 88"
Cohesion: 0.24
Nodes (10): Stick-scroll controller (stickScroll.ts), Definition of done, Quality gates G0 to G6, FR-16 Scrolling while generating, Testing (agentic), End-to-end suite (scripts/e2e), Test layers, Terminal app pty checks (+2 more)

### Community 90 - "Community 90"
Cohesion: 0.36
Nodes (9): router(), delete_agent(), delete_skill(), get_kit(), project_path(), remove(), save(), save_agent() (+1 more)

### Community 91 - "Community 91"
Cohesion: 0.24
Nodes (7): llamacpp_hf(), gguf_fit(), suggest_file(), files(), test_gguf_fit_follows_the_file_size_and_the_hardware(), test_split_files_are_never_suggested(), test_the_suggested_file_is_the_preferred_quantization_that_fits_the_gpu()

### Community 93 - "Community 93"
Cohesion: 0.29
Nodes (4): _block_network(), build_converter(), _limits(), main()

### Community 95 - "Community 95"
Cohesion: 0.36
Nodes (8): zeus_home(), item(), project(), test_a_chat_remembers_its_agent_and_the_file_mirror_keeps_it(), test_bad_input_is_a_400(), test_project_scope_needs_a_real_folder(), test_save_list_delete_in_both_scopes(), test_engine_settings_are_mirrored_to_settings_json_and_restored()

### Community 96 - "Community 96"
Cohesion: 0.40
Nodes (7): converse(), new_chat(), test_a_chat_without_a_folder_lives_in_a_hidden_scratch_project(), test_a_wrong_folder_is_asked_again(), test_creating_a_file_asks_for_a_folder_then_works_there(), test_declining_the_folder_creates_nothing(), test_plain_conversation_never_asks_for_a_folder()

### Community 97 - "Community 97"
Cohesion: 0.20
Nodes (10): FR-08 Missions, FR-13 Session memory, Package checks (release only), Project memory and rolling summary, Missions (MissionRunner) and model-aware prompting, Package removal (prerm, postrm, cleanup), SQLite plus .zeus mirror persistence, Reset to a fresh installation (+2 more)

### Community 98 - "Community 98"
Cohesion: 0.20
Nodes (8): monaco-editor@^0.57.0, @monaco-editor/react@^4.7.0, EXT, monaco-editor/basic-languages/monaco.contribution, monaco-editor/editor/editor.api, monaco-editor/editor/editor.worker?worker, monaco-editor, @monaco-editor/react

### Community 99 - "Community 99"
Cohesion: 0.25
Nodes (5): activity_of(), _fit(), options(), render(), test_best_activity_aliases_and_options()

### Community 101 - "Community 101"
Cohesion: 0.33
Nodes (6): for_family(), match_ollama(), _norm(), ollama_key(), test_for_family_reports_scores_and_fit_per_size(), test_ollama_key_and_matching()

### Community 103 - "Community 103"
Cohesion: 0.25
Nodes (6): assess(), overview(), quality_word(), test_assess_detail_lists_every_quant_and_picks_the_best_that_fits(), test_best_here_prefers_a_fast_moe_over_a_tiny_model_that_merely_fits(), test_overview_ranks_by_score_and_picks_a_best_model_for_this_machine()

### Community 105 - "Community 105"
Cohesion: 0.29
Nodes (7): Permission modes and policy, Security design table, FR-10 Permissions, Zeus-Agent architecture (Phase 1), Agent turn flow, Security properties (approval, path safety, no overwrite), Approvals in the terminal (Yes, Yes for session, No)

### Community 106 - "Community 106"
Cohesion: 0.32
Nodes (6): CARGO_HTTP_LOW_SPEED_LIMIT, CARGO_HTTP_TIMEOUT, CARGO_NET_RETRY, need(), build-deb.sh script, usage()

### Community 107 - "Community 107"
Cohesion: 0.38
Nodes (4): router(), arena_detail(), arena_family(), arena_overview()

### Community 108 - "Community 108"
Cohesion: 0.29
Nodes (6): @tailwindcss/vite@^4.3.5, vite@^8.3.8, @vitejs/plugin-react@^6.3.0, @tailwindcss/vite, vite, @vitejs/plugin-react

### Community 109 - "Community 109"
Cohesion: 0.33
Nodes (4): extract_json(), read_verdict(), test_helpers(), test_model_cannot_accept_its_own_work_when_a_criterion_is_unmet()

### Community 110 - "Community 110"
Cohesion: 0.33
Nodes (3): wipe_database(), test_wipe_database_empties_every_table_and_resets_ids(), test_old_database_is_migrated_with_session_uids()

### Community 111 - "Community 111"
Cohesion: 0.33
Nodes (5): clean_settings(), default_config(), merged_config(), test_clean_settings_keeps_only_valid_values(), test_merged_config_survives_garbage()

### Community 112 - "Community 112"
Cohesion: 0.33
Nodes (4): find_gpu(), hardware_profile(), test_find_gpu_matches_laptop_names_loosely_and_flags_them(), test_hardware_profile_uses_gib_and_discounts_laptop_bandwidth()

### Community 115 - "Community 115"
Cohesion: 0.33
Nodes (5): description, identifier, permissions, $schema, windows

### Community 116 - "Community 116"
Cohesion: 0.40
Nodes (3): build_args(), test_build_args_for_a_gpu_and_a_cpu_machine(), test_build_args_user_settings_and_extra_args()

### Community 117 - "Community 117"
Cohesion: 0.40
Nodes (5): scripts, build, dev, test, typecheck

### Community 120 - "Community 120"
Cohesion: 0.50
Nodes (4): FR-04 Auto model mode, Arena model rankings and hardware fit, Auto model routing (AutoRouter), Model library (every model on ollama.com)

### Community 121 - "Community 121"
Cohesion: 0.50
Nodes (4): Baseline measurements (0.2.1), Architecture, performance and build consolidation plan, Project structure and import rules, Package import rules (ALLOWED layering)

## Knowledge Gaps
- **28 isolated node(s):** `CARGO_HTTP_TIMEOUT`, `CARGO_HTTP_LOW_SPEED_LIMIT`, `CARGO_NET_RETRY`, `PATH`, `zeus` (+23 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 951 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **53 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Cli` connect `CLI Agent Session` to `CLI Argument Parsing`, `Community 99`, `Community 100`, `CLI Info Commands`, `Live Preview and Console`, `Community 81`, `Terminal Full-Screen UI`, `Community 85`, `CLI Help and Context Views`, `Community 123`?**
  _High betweenness centrality (0.041) - this node is a cross-community bridge._
- **Are the 9 inferred relationships involving `Cli` (e.g. with `Api` and `ApiError`) actually correct?**
  _`Cli` has 9 INFERRED edges - model-reasoned connections that need verification._
- **What connects `CARGO_HTTP_TIMEOUT`, `CARGO_HTTP_LOW_SPEED_LIMIT`, `CARGO_NET_RETRY` to the rest of the system?**
  _28 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `E2E Test Harness` be split into smaller, more focused modules?**
  _Cohesion score 0.050073637702503684 - nodes in this community are weakly interconnected._
- **Why does `LlamaCppProvider` connect `llama.cpp Model Storage` to `Community 33`, `Community 34`, `Community 68`, `Community 38`, `Community 39`, `llama.cpp Provider Config`, `llama-server Finder`, `Model Info and Quantization`, `Community 59`?**
  _High betweenness centrality (0.041) - this node is a cross-community bridge._
- **Should `CLI Argument Parsing` be split into smaller, more focused modules?**
  _Cohesion score 0.03392612859097127 - nodes in this community are weakly interconnected._
- **Why does `Database` connect `Community 33` to `Community 34`, `Reset and Maintenance API`, `Community 38`, `Community 71`, `Community 70`, `Community 41`, `Community 74`, `Community 39`, `Community 46`, `Community 110`, `Community 48`, `llama.cpp Provider Config`, `llama-server Finder`, `Community 53`, `Model Info and Quantization`, `Agent Engine Loop`, `llama.cpp Model Storage`, `Community 31`?**
  _High betweenness centrality (0.032) - this node is a cross-community bridge._