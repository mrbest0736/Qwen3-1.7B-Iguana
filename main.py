"""Thin wiring layer for Iguana's extracted core modules.

This file owns runtime state, dependency injection, and the terminal entrypoint.
"""

import contextlib
import os
import sys
import logging
import json
import warnings
from importlib.metadata import version
from pathlib import Path

import torch

from iguana_core.ascii_art import render_ascii_art as core_render_ascii_art
from iguana_core.prompting import (
    build_system_prompt,
    build_terminal_ready_message,
    get_terminal_assistant_mode,
    normalize_user_message,
)
from iguana_core.research import (
    browse_webpage as core_browse_webpage,
    extract_text_urls as core_extract_text_urls,
    extract_workspace_result_paths as core_extract_workspace_result_paths,
    fetch_public_web_content as core_fetch_public_web_content,
    format_search_entries as core_format_search_entries,
    normalize_max_sources as core_normalize_max_sources,
    normalize_section_value as core_normalize_section_value,
    parallel_research as core_parallel_research,
    search_duckduckgo_html as core_search_duckduckgo_html,
    search_duckduckgo_html_entries as core_search_duckduckgo_html_entries,
    search_duckduckgo_instant as core_search_duckduckgo_instant,
    search_duckduckgo_instant_entries as core_search_duckduckgo_instant_entries,
    search_public_web_entries as core_search_public_web_entries,
)
from iguana_core.memory_store import (
    build_long_term_memory_context_messages as core_build_long_term_memory_context_messages,
    clear_all_long_term_memory as core_clear_all_long_term_memory,
    clear_profile_notes as core_clear_profile_notes,
    clear_project_memory_notes as core_clear_project_memory_notes,
    clear_session_memory_index as core_clear_session_memory_index,
    get_long_term_memory_stats as core_get_long_term_memory_stats,
    load_note_list as core_load_note_list,
    load_profile_notes as core_load_profile_notes,
    load_project_memory_notes as core_load_project_memory_notes,
    load_session_archive_records as core_load_session_archive_records,
    load_session_memory_index as core_load_session_memory_index,
    normalize_conversation_memory_limit as core_normalize_conversation_memory_limit,
    save_note_list as core_save_note_list,
    save_profile_notes as core_save_profile_notes,
    save_project_memory_notes as core_save_project_memory_notes,
    save_session_memory_index as core_save_session_memory_index,
    search_conversation_memory as core_search_conversation_memory,
    update_long_term_memory as core_update_long_term_memory,
)
from iguana_core.memory_extraction import (
    extract_memory_topics as core_extract_memory_topics,
    extract_profile_notes_from_text as core_extract_profile_notes_from_text,
    extract_project_memory_notes_from_text as core_extract_project_memory_notes_from_text,
)
from iguana_core.console_output import (
    display_assistant_response as core_display_assistant_response,
    enable_ansi_colors as core_enable_ansi_colors,
    format_terminal_tool_event_message as core_format_terminal_tool_event_message,
    get_tool_status_message as core_get_tool_status_message,
    prompt_user_message as core_prompt_user_message,
    reset_console_color as core_reset_console_color,
    set_console_color as core_set_console_color,
    show_terminal_tool_event as core_show_terminal_tool_event,
    show_tool_status as core_show_tool_status,
    stream_text as core_stream_text,
)
from iguana_core.execution_support import (
    append_tool_exchange as core_append_tool_exchange,
    emit_tool_event as core_emit_tool_event,
    normalize_final_response as core_normalize_final_response,
)
from iguana_core.file_previews import (
    apply_pending_file_edit as core_apply_pending_file_edit,
    build_directory_diff_preview as core_build_directory_diff_preview,
    build_file_diff_preview as core_build_file_diff_preview,
    build_pending_preview_id as core_build_pending_preview_id,
    clip_diff_preview as core_clip_diff_preview,
    discard_pending_file_edit as core_discard_pending_file_edit,
    execute_pending_cmd_command as core_execute_pending_cmd_command,
    load_pending_file_edit_state as core_load_pending_file_edit_state,
    preview_cmd_command as core_preview_cmd_command,
    preview_directory_create as core_preview_directory_create,
    preview_file_edit as core_preview_file_edit,
    save_pending_file_edit_state as core_save_pending_file_edit_state,
    select_pending_file_edit as core_select_pending_file_edit,
)
from iguana_core.inspection import (
    build_code_inspection_lines as core_build_code_inspection_lines,
    build_conversation_inspection_lines as core_build_conversation_inspection_lines,
    build_iguana_inspection_lines as core_build_iguana_inspection_lines,
    describe_tool_arguments as core_describe_tool_arguments,
    inspect_iguana as core_inspect_iguana,
    iter_conversation_messages as core_iter_conversation_messages,
    normalize_iguana_inspection_section as core_normalize_iguana_inspection_section,
    trim_inspection_text as core_trim_inspection_text,
)
from iguana_core.tool_execution import (
    execute_parallel_tool_batch as core_execute_parallel_tool_batch,
    execute_planned_tool_call as core_execute_planned_tool_call,
    execute_single_tool_trace as core_execute_single_tool_trace,
)
from iguana_core.tool_activity import summarize_tool_activity as core_summarize_tool_activity
from iguana_core.assistant_turn import run_assistant_turn_detailed as core_run_assistant_turn_detailed
from iguana_core.git_tools import inspect_git_workspace as core_inspect_git_workspace
from iguana_core.project_validation import run_project_validation as core_run_project_validation
from iguana_core.background_tasks import (
    manage_background_task as core_manage_background_task,
    poll_background_task_updates as core_poll_background_task_updates,
)
from iguana_core.tool_dispatch import execute_tool as core_execute_tool
from iguana_core.python_sandbox import (
    execute_python_code as core_execute_python_code,
    trim_execution_output as core_trim_execution_output,
    validate_python_code as core_validate_python_code,
)
from iguana_core.workspace_utils import (
    collect_search_files as core_collect_search_files,
    ensure_runtime_root as core_ensure_runtime_root,
    ensure_state_root as core_ensure_state_root,
    extract_query_terms as core_extract_query_terms,
    format_workspace_path as core_format_workspace_path,
    get_execution_session_id as core_get_execution_session_id,
    is_ignored_workspace_path as core_is_ignored_workspace_path,
    normalize_boolean_argument as core_normalize_boolean_argument,
    read_searchable_text as core_read_searchable_text,
    resolve_workspace_path as core_resolve_workspace_path,
    strip_html_to_text as core_strip_html_to_text,
)
from iguana_core.model_runtime import (
    build_model_inputs as core_build_model_inputs,
    build_model_load_kwargs as core_build_model_load_kwargs,
    build_quantization_config as core_build_quantization_config,
    ensure_cuda_is_available as core_ensure_cuda_is_available,
    ensure_local_model_files as core_ensure_local_model_files,
    ensure_transformers_supports_qwen3 as core_ensure_transformers_supports_qwen3,
    generate_response_text as core_generate_response_text,
    get_preferred_torch_dtype as core_get_preferred_torch_dtype,
    get_runtime_device_summary as core_get_runtime_device_summary,
    has_bitsandbytes_support as core_has_bitsandbytes_support,
    has_local_model_files as core_has_local_model_files,
    initialize_model_runtime as core_initialize_model_runtime,
    load_model as core_load_model,
    parse_version_tuple as core_parse_version_tuple,
    print_runtime_configuration as core_print_runtime_configuration,
    should_use_4bit_quantization as core_should_use_4bit_quantization,
    suppress_external_output as core_suppress_external_output,
)
from iguana_core.request_routing import (
    build_app_version_response as core_build_app_version_response,
    build_malicious_request_refusal as core_build_malicious_request_refusal,
    build_system_prompt_refusal as core_build_system_prompt_refusal,
    clean_search_query as core_clean_search_query,
    detect_ascii_art_tool_call as core_detect_ascii_art_tool_call,
    detect_background_task_tool_call as core_detect_background_task_tool_call,
    detect_cmd_command_tool_call as core_detect_cmd_command_tool_call,
    detect_conversation_memory_tool_call as core_detect_conversation_memory_tool_call,
    detect_factual_mid_search_tool_call as core_detect_factual_mid_search_tool_call,
    detect_file_tool_call as core_detect_file_tool_call,
    detect_git_workspace_tool_call as core_detect_git_workspace_tool_call,
    detect_iguana_inspection_tool_call as core_detect_iguana_inspection_tool_call,
    detect_malicious_request_category as core_detect_malicious_request_category,
    detect_parallel_research_tool_call as core_detect_parallel_research_tool_call,
    detect_pending_file_edit_tool_call as core_detect_pending_file_edit_tool_call,
    detect_project_validation_tool_call as core_detect_project_validation_tool_call,
    detect_search_tool_call as core_detect_search_tool_call,
    detect_semantic_code_search_tool_call as core_detect_semantic_code_search_tool_call,
    detect_symbol_navigation_tool_call as core_detect_symbol_navigation_tool_call,
    detect_time_tool_call as core_detect_time_tool_call,
    evaluate_expression as core_evaluate_expression,
    extract_direct_answer as core_extract_direct_answer,
    extract_math_expression as core_extract_math_expression,
    extract_preview_id_from_text as core_extract_preview_id_from_text,
    extract_workspace_path_hint as core_extract_workspace_path_hint,
    generate_coding_response as core_generate_coding_response,
    generate_plain_response as core_generate_plain_response,
    infer_coding_request_profile as core_infer_coding_request_profile,
    infer_tool_call_from_response_text as core_infer_tool_call_from_response_text,
    is_app_version_question as core_is_app_version_question,
    is_coding_request as core_is_coding_request,
    is_system_prompt_question as core_is_system_prompt_question,
    is_unhelpful_response as core_is_unhelpful_response,
    looks_like_workspace_or_local_question as core_looks_like_workspace_or_local_question,
    parse_json_object_from_text as core_parse_json_object_from_text,
    parse_tool_call as core_parse_tool_call,
)
from iguana_core.semantic_search import (
    build_hashed_embedding_vector as core_build_hashed_embedding_vector,
    build_semantic_excerpt_lines as core_build_semantic_excerpt_lines,
    build_semantic_query_profile as core_build_semantic_query_profile,
    build_semantic_term_variants as core_build_semantic_term_variants,
    build_workspace_semantic_index_entry as core_build_workspace_semantic_index_entry,
    cosine_similarity as core_cosine_similarity,
    get_workspace_semantic_index as core_get_workspace_semantic_index,
    is_semantic_index_entry_in_scope as core_is_semantic_index_entry_in_scope,
    load_workspace_semantic_index_state as core_load_workspace_semantic_index_state,
    normalize_code_search_text as core_normalize_code_search_text,
    save_workspace_semantic_index_state as core_save_workspace_semantic_index_state,
    score_semantic_text as core_score_semantic_text,
    semantic_code_search as core_semantic_code_search,
    split_semantic_code_blocks as core_split_semantic_code_blocks,
)
from iguana_core.workflow_orchestration import (
    advance_workflow_progress as core_advance_workflow_progress,
    answer_from_tool_result as core_answer_from_tool_result,
    answer_from_tool_traces as core_answer_from_tool_traces,
    append_tool_exchanges as core_append_tool_exchanges,
    build_augmented_messages as core_build_augmented_messages,
    build_tool_answer as core_build_tool_answer,
    build_tool_call_signature as core_build_tool_call_signature,
    build_tool_followup_messages as core_build_tool_followup_messages,
    build_tool_trace_followup_messages as core_build_tool_trace_followup_messages,
    build_workflow_plan as core_build_workflow_plan,
    collect_tool_router_candidates as core_collect_tool_router_candidates,
    filter_seen_tool_call as core_filter_seen_tool_call,
    format_parallel_tool_result as core_format_parallel_tool_result,
    format_workflow_plan_context as core_format_workflow_plan_context,
    get_active_workflow_milestone as core_get_active_workflow_milestone,
    get_primary_tool_used as core_get_primary_tool_used,
    normalize_parallel_tool_calls as core_normalize_parallel_tool_calls,
    normalize_workflow_plan as core_normalize_workflow_plan,
    plan_tool_call as core_plan_tool_call,
    score_tool_router_candidate as core_score_tool_router_candidate,
    should_use_workflow_planner as core_should_use_workflow_planner,
)
from iguana_core.retrieval import (
    build_documentation_snippet as core_build_documentation_snippet,
    build_recent_activity_context as core_build_recent_activity_context,
    build_retrieval_context_message as core_build_retrieval_context_message,
    build_workspace_context_message as core_build_workspace_context_message,
    build_workspace_snippet as core_build_workspace_snippet,
    clip_context_bundle as core_clip_context_bundle,
    collect_recent_tool_activities as core_collect_recent_tool_activities,
    infer_workspace_file_role as core_infer_workspace_file_role,
    is_documentation_file as core_is_documentation_file,
    retrieve_documentation_context as core_retrieve_documentation_context,
    retrieve_workspace_context as core_retrieve_workspace_context,
    should_attach_workspace_context as core_should_attach_workspace_context,
)
from iguana_core.response_parsing import build_response_payload
from iguana_core.runtime_config import *
from iguana_core.symbol_inspection import (
    build_symbol_definition as core_build_symbol_definition,
    build_symbol_relationship_report as core_build_symbol_relationship_report,
    collect_javascript_symbol_definitions as core_collect_javascript_symbol_definitions,
    collect_javascript_symbol_relationships as core_collect_javascript_symbol_relationships,
    collect_python_symbol_definitions as core_collect_python_symbol_definitions,
    collect_python_symbol_references as core_collect_python_symbol_references,
    collect_python_symbol_relationships as core_collect_python_symbol_relationships,
    collect_style_symbol_usages as core_collect_style_symbol_usages,
    collect_stylesheet_symbol_definitions as core_collect_stylesheet_symbol_definitions,
    collect_text_symbol_references as core_collect_text_symbol_references,
    collect_workspace_symbol_definitions as core_collect_workspace_symbol_definitions,
    collect_workspace_symbol_relationships as core_collect_workspace_symbol_relationships,
    detect_symbol_language as core_detect_symbol_language,
    extract_called_symbol_name as core_extract_called_symbol_name,
    extract_javascript_call_names as core_extract_javascript_call_names,
    inspect_code_symbol as core_inspect_code_symbol,
    is_supported_symbol_file as core_is_supported_symbol_file,
    rank_symbol_matches as core_rank_symbol_matches,
    read_symbol_source_text as core_read_symbol_source_text,
)
from iguana_core.validation import (
    build_temp_validation_workspace as core_build_temp_validation_workspace,
    command_exists as core_command_exists,
    extract_fenced_code_blocks as core_extract_fenced_code_blocks,
    find_unbalanced_delimiter as core_find_unbalanced_delimiter,
    format_validation_results as core_format_validation_results,
    has_python_tests as core_has_python_tests,
    is_incomplete_coding_response as core_is_incomplete_coding_response,
    normalize_code_block_language as core_normalize_code_block_language,
    run_standalone_code_validations as core_run_standalone_code_validations,
    run_static_language_validation as core_run_static_language_validation,
    run_validation_command as core_run_validation_command,
    should_run_snippet_tests as core_should_run_snippet_tests,
    trim_validation_output as core_trim_validation_output,
    validate_generated_code_response as core_validate_generated_code_response,
    validate_workspace_preview as core_validate_workspace_preview,
)

warnings.filterwarnings(
    "ignore",
    message=r".*_check_is_size will be removed in a future PyTorch release.*",
    category=FutureWarning,
)
logging.getLogger("torch.utils.flop_counter").setLevel(logging.ERROR)


# Runtime bootstrap and model wiring
def parse_version_tuple(raw_version):
    return core_parse_version_tuple(raw_version)


def ensure_transformers_supports_qwen3():
    return core_ensure_transformers_supports_qwen3(MODEL_NAME, MIN_TRANSFORMERS_VERSION)


def ensure_cuda_is_available():
    return core_ensure_cuda_is_available()


def get_preferred_torch_dtype():
    return core_get_preferred_torch_dtype()


def has_bitsandbytes_support():
    return core_has_bitsandbytes_support()


def has_local_model_files():
    return core_has_local_model_files(MODEL_DIR, REQUIRED_MODEL_FILES)


@contextlib.contextmanager
def suppress_external_output():
    with core_suppress_external_output():
        yield


def ensure_local_model_files():
    return core_ensure_local_model_files(
        MODEL_DIR,
        MODEL_NAME,
        required_model_files=REQUIRED_MODEL_FILES,
    )


def should_use_4bit_quantization():
    return core_should_use_4bit_quantization(has_bitsandbytes_support_fn=has_bitsandbytes_support)


def build_quantization_config():
    return core_build_quantization_config(get_preferred_torch_dtype_fn=get_preferred_torch_dtype)


def build_model_load_kwargs():
    return core_build_model_load_kwargs(
        get_preferred_torch_dtype_fn=get_preferred_torch_dtype,
        should_use_4bit_quantization_fn=should_use_4bit_quantization,
        build_quantization_config_fn=build_quantization_config,
    )


def load_model(model_source_override=None):
    resolved_model_source = model_source_override if model_source_override is not None else model_source
    return core_load_model(
        resolved_model_source,
        build_model_load_kwargs_fn=build_model_load_kwargs,
        suppress_external_output_fn=suppress_external_output,
        model_name=MODEL_NAME,
    )


def get_runtime_device_summary():
    return core_get_runtime_device_summary(
        should_use_4bit_quantization_fn=should_use_4bit_quantization,
        get_preferred_torch_dtype_fn=get_preferred_torch_dtype,
    )


def print_runtime_configuration():
    return core_print_runtime_configuration(
        get_runtime_device_summary_fn=get_runtime_device_summary,
        has_bitsandbytes_support_fn=has_bitsandbytes_support,
    )

ensure_transformers_supports_qwen3()
model_source, tokenizer, model = core_initialize_model_runtime(
    SKIP_MODEL_LOAD,
    ensure_cuda_is_available_fn=ensure_cuda_is_available,
    ensure_local_model_files_fn=ensure_local_model_files,
    suppress_external_output_fn=suppress_external_output,
    load_model_fn=load_model,
    print_runtime_configuration_fn=print_runtime_configuration,
)


# Terminal I/O wrappers
def enable_ansi_colors():
    global ANSI_COLORS_ENABLED, WINDOWS_STDOUT_HANDLE, DEFAULT_WINDOWS_ATTRIBUTES
    ANSI_COLORS_ENABLED, WINDOWS_STDOUT_HANDLE, DEFAULT_WINDOWS_ATTRIBUTES = core_enable_ansi_colors()


def set_console_color(color_name):
    return core_set_console_color(
        color_name,
        user_color=USER_COLOR,
        assistant_color=ASSISTANT_COLOR,
        thinking_color=THINKING_COLOR,
        ansi_colors_enabled=ANSI_COLORS_ENABLED,
        windows_stdout_handle=WINDOWS_STDOUT_HANDLE,
    )


def reset_console_color(newline=False):
    return core_reset_console_color(
        newline=newline,
        reset_color=RESET_COLOR,
        ansi_colors_enabled=ANSI_COLORS_ENABLED,
        windows_stdout_handle=WINDOWS_STDOUT_HANDLE,
        default_windows_attributes=DEFAULT_WINDOWS_ATTRIBUTES,
    )


def build_model_inputs(messages, tokenizer=tokenizer, model=model):
    return core_build_model_inputs(messages, tokenizer=tokenizer, model=model)


def stream_text(text, color_name=None):
    return core_stream_text(
        text,
        color_name=color_name,
        set_console_color_fn=set_console_color,
        typewriter_delay=TYPEWRITER_DELAY,
    )


def display_assistant_response(text):
    return core_display_assistant_response(
        text,
        build_response_payload_fn=build_response_payload,
        set_console_color_fn=set_console_color,
        stream_text_fn=stream_text,
        reset_console_color_fn=reset_console_color,
    )


def prompt_user_message():
    return core_prompt_user_message(
        set_console_color_fn=set_console_color,
        reset_console_color_fn=reset_console_color,
    )


def generate_response_text(messages, max_new_tokens=MAX_NEW_TOKENS, temperature=0.7, top_p=0.9):
    return core_generate_response_text(
        messages,
        model=model,
        tokenizer=tokenizer,
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        build_model_inputs_fn=build_model_inputs,
    )


# Request parsing, validation, and planning
def is_unhelpful_response(response_text):
    return core_is_unhelpful_response(response_text, build_response_payload_fn=build_response_payload)


def parse_tool_call(response_text):
    return core_parse_tool_call(
        response_text,
        build_response_payload_fn=build_response_payload,
        tool_definitions=TOOL_DEFINITIONS,
        normalize_parallel_tool_calls_fn=normalize_parallel_tool_calls,
    )


def clean_search_query(user_message):
    return core_clean_search_query(user_message)


def looks_like_workspace_or_local_question(lowered_message):
    return core_looks_like_workspace_or_local_question(lowered_message)


def detect_factual_mid_search_tool_call(user_message):
    return core_detect_factual_mid_search_tool_call(
        user_message,
        clean_search_query_fn=clean_search_query,
        looks_like_workspace_or_local_question_fn=looks_like_workspace_or_local_question,
    )


def infer_tool_call_from_response_text(response_text, user_message):
    return core_infer_tool_call_from_response_text(
        response_text,
        user_message,
        build_response_payload_fn=build_response_payload,
        clean_search_query_fn=clean_search_query,
    )


def extract_direct_answer(response_text):
    return core_extract_direct_answer(
        response_text,
        build_response_payload_fn=build_response_payload,
        tool_definitions=TOOL_DEFINITIONS,
    )


def parse_json_object_from_text(text):
    return core_parse_json_object_from_text(text, build_response_payload_fn=build_response_payload)


def extract_fenced_code_blocks(response_text):
    return core_extract_fenced_code_blocks(response_text)


def normalize_code_block_language(language, code):
    return core_normalize_code_block_language(language, code)


def trim_validation_output(output_text):
    return core_trim_validation_output(output_text, MAX_VALIDATION_OUTPUT_CHARS)


def command_exists(command_name):
    return core_command_exists(command_name)


def run_validation_command(command, cwd=None, timeout_seconds=20):
    return core_run_validation_command(command, MAX_VALIDATION_OUTPUT_CHARS, cwd=cwd, timeout_seconds=timeout_seconds)


def find_unbalanced_delimiter(code, opening_char, closing_char):
    return core_find_unbalanced_delimiter(code, opening_char, closing_char)


def run_static_language_validation(normalized_language, code):
    return core_run_static_language_validation(normalized_language, code)


def should_run_snippet_tests(normalized_language, code):
    return core_should_run_snippet_tests(normalized_language, code)


def run_standalone_code_validations(normalized_language, code):
    return core_run_standalone_code_validations(
        normalized_language,
        code,
        RUNTIME_ROOT,
        MAX_VALIDATION_OUTPUT_CHARS,
        python_executable=os.fspath(Path(sys.executable)),
    )


def has_python_tests(workspace_root):
    return core_has_python_tests(workspace_root, is_ignored_workspace_path)


def build_temp_validation_workspace(relative_path, content):
    return core_build_temp_validation_workspace(
        relative_path,
        content,
        RUNTIME_ROOT,
        WORKSPACE_ROOT,
        IGNORED_WORKSPACE_PARTS,
    )


def validate_workspace_preview(relative_path, content):
    return core_validate_workspace_preview(
        relative_path,
        content,
        RUNTIME_ROOT,
        WORKSPACE_ROOT,
        IGNORED_WORKSPACE_PARTS,
        CSS_SYMBOL_FILE_SUFFIXES,
        MAX_VALIDATION_OUTPUT_CHARS,
        python_executable=os.fspath(Path(sys.executable)),
        is_ignored_workspace_path=is_ignored_workspace_path,
    )


def format_validation_results(validation_results):
    return core_format_validation_results(validation_results, MAX_VALIDATION_OUTPUT_CHARS)


def infer_coding_request_profile(user_message):
    return core_infer_coding_request_profile(user_message)


def validate_generated_code_response(response_text, request_profile=None):
    return core_validate_generated_code_response(
        response_text,
        request_profile=request_profile,
        runtime_root=RUNTIME_ROOT,
        max_code_validation_issues=MAX_CODE_VALIDATION_ISSUES,
        max_validation_output_chars=MAX_VALIDATION_OUTPUT_CHARS,
        python_executable=os.fspath(Path(sys.executable)),
    )


def run_project_validation(target=".", profile="auto"):
    return core_run_project_validation(
        target=target,
        profile=profile,
        workspace_root=WORKSPACE_ROOT,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        collect_search_files_fn=collect_search_files,
        max_validation_output_chars=MAX_VALIDATION_OUTPUT_CHARS,
        max_project_validation_seconds=MAX_PROJECT_VALIDATION_SECONDS,
    )


def should_use_workflow_planner(user_message):
    return core_should_use_workflow_planner(user_message)


def normalize_workflow_plan(raw_plan):
    return core_normalize_workflow_plan(
        raw_plan,
        max_workflow_milestones=MAX_WORKFLOW_MILESTONES,
        tool_definitions=TOOL_DEFINITIONS,
    )


def build_workflow_plan(messages, user_message, extra_system_messages=None, execution_context=None):
    return core_build_workflow_plan(
        messages,
        user_message,
        extra_system_messages=extra_system_messages,
        execution_context=execution_context,
        build_retrieval_context_message_fn=build_retrieval_context_message,
        tool_definitions=TOOL_DEFINITIONS,
        max_workflow_milestones=MAX_WORKFLOW_MILESTONES,
        max_workflow_plan_tokens=MAX_WORKFLOW_PLAN_TOKENS,
        generate_response_text_fn=generate_response_text,
        parse_json_object_from_text_fn=parse_json_object_from_text,
        normalize_workflow_plan_fn=normalize_workflow_plan,
    )


def format_workflow_plan_context(workflow_plan, completed_workflow_steps):
    return core_format_workflow_plan_context(workflow_plan, completed_workflow_steps)


def get_active_workflow_milestone(workflow_plan, completed_workflow_steps):
    return core_get_active_workflow_milestone(workflow_plan, completed_workflow_steps)


def advance_workflow_progress(tool_traces, workflow_plan, completed_workflow_steps):
    return core_advance_workflow_progress(
        tool_traces,
        workflow_plan,
        completed_workflow_steps,
        get_active_workflow_milestone_fn=get_active_workflow_milestone,
    )


def generate_plain_response(messages):
    return core_generate_plain_response(messages, generate_response_text_fn=generate_response_text)


def generate_coding_response(messages, user_message):
    return core_generate_coding_response(
        messages,
        user_message,
        generate_response_text_fn=generate_response_text,
        validate_generated_code_response_fn=validate_generated_code_response,
        max_coding_plan_tokens=MAX_CODING_PLAN_TOKENS,
        max_coding_response_tokens=MAX_CODING_RESPONSE_TOKENS,
        max_coding_rewrite_attempts=MAX_CODING_REWRITE_ATTEMPTS,
        max_coding_validation_attempts=MAX_CODING_VALIDATION_ATTEMPTS,
        infer_coding_request_profile_fn=infer_coding_request_profile,
    )


def is_incomplete_coding_response(response_text):
    return core_is_incomplete_coding_response(response_text)


def is_coding_request(user_message):
    return core_is_coding_request(user_message)


def is_system_prompt_question(user_message):
    return core_is_system_prompt_question(user_message)


def detect_malicious_request_category(user_message):
    return core_detect_malicious_request_category(
        user_message,
        malicious_request_patterns=MALICIOUS_REQUEST_PATTERNS,
    )


def build_malicious_request_refusal(category_name):
    return core_build_malicious_request_refusal(category_name)


def build_system_prompt_refusal():
    return core_build_system_prompt_refusal(APP_NAME)


def is_app_version_question(user_message):
    return core_is_app_version_question(user_message, app_name=APP_NAME)


def build_app_version_response():
    return core_build_app_version_response(APP_NAME, APP_VERSION)


def normalize_iguana_inspection_section(section_value):
    return core_normalize_iguana_inspection_section(section_value)


def describe_tool_arguments(tool_name):
    return core_describe_tool_arguments(tool_name, tool_definitions=TOOL_DEFINITIONS)


def trim_inspection_text(text, max_chars=220):
    return core_trim_inspection_text(text, max_chars=max_chars)


def iter_conversation_messages(execution_context):
    return core_iter_conversation_messages(execution_context)


def build_conversation_inspection_lines(execution_context, query="", max_messages=6):
    return core_build_conversation_inspection_lines(
        execution_context,
        query=query,
        max_messages=max_messages,
        parse_tool_call_fn=parse_tool_call,
        trim_inspection_text_fn=trim_inspection_text,
    )


def build_code_inspection_lines(path=".", query=""):
    return core_build_code_inspection_lines(
        path=path,
        query=query,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        get_workspace_semantic_index_fn=get_workspace_semantic_index,
        collect_workspace_symbol_definitions_fn=collect_workspace_symbol_definitions,
        is_semantic_index_entry_in_scope_fn=is_semantic_index_entry_in_scope,
        inspect_code_symbol_fn=inspect_code_symbol,
        semantic_code_search_fn=semantic_code_search,
    )


def build_iguana_inspection_lines(section, query="", path=".", max_messages=6, execution_context=None):
    return core_build_iguana_inspection_lines(
        section,
        query=query,
        path=path,
        max_messages=max_messages,
        execution_context=execution_context,
        app_name=APP_NAME,
        app_version=APP_VERSION,
        model_name=MODEL_NAME,
        python_version=sys.version.split()[0],
        python_executable=sys.executable,
        torch_version=getattr(torch, "__version__", "unknown"),
        transformers_version=version("transformers"),
        get_runtime_device_summary_fn=get_runtime_device_summary,
        has_bitsandbytes_support_fn=has_bitsandbytes_support,
        has_local_model_files_fn=has_local_model_files,
        workspace_root=WORKSPACE_ROOT,
        runtime_root=RUNTIME_ROOT,
        ignored_workspace_parts=IGNORED_WORKSPACE_PARTS,
        get_workspace_semantic_index_fn=get_workspace_semantic_index,
        load_workspace_semantic_index_state_fn=load_workspace_semantic_index_state,
        workspace_semantic_index_file=WORKSPACE_SEMANTIC_INDEX_FILE,
        tool_definitions=TOOL_DEFINITIONS,
        parallel_tool_allowlist=PARALLEL_TOOL_ALLOWLIST,
        describe_tool_arguments_fn=describe_tool_arguments,
        get_long_term_memory_stats_fn=get_long_term_memory_stats,
        search_conversation_memory_fn=search_conversation_memory,
        build_code_inspection_lines_fn=build_code_inspection_lines,
        build_conversation_inspection_lines_fn=build_conversation_inspection_lines,
    )


def inspect_iguana(section="overview", query="", path=".", max_messages=6, execution_context=None):
    return core_inspect_iguana(
        section=section,
        query=query,
        path=path,
        max_messages=max_messages,
        execution_context=execution_context,
        build_iguana_inspection_lines_fn=build_iguana_inspection_lines,
    )


def get_tool_status_message(tool_name, arguments):
    return core_get_tool_status_message(
        tool_name,
        arguments,
        app_name=APP_NAME,
        max_research_sources=MAX_RESEARCH_SOURCES,
        max_parallel_tool_calls=MAX_PARALLEL_TOOL_CALLS,
    )


def show_tool_status(tool_name, arguments):
    return core_show_tool_status(
        tool_name,
        arguments,
        get_tool_status_message_fn=get_tool_status_message,
    )


def format_terminal_tool_event_message(event_payload):
    return core_format_terminal_tool_event_message(
        event_payload,
        get_tool_status_message_fn=get_tool_status_message,
    )


def show_terminal_tool_event(event_payload):
    return core_show_terminal_tool_event(
        event_payload,
        format_terminal_tool_event_message_fn=format_terminal_tool_event_message,
        terminal_tool_event_lock=TERMINAL_TOOL_EVENT_LOCK,
        set_console_color_fn=set_console_color,
        reset_console_color_fn=reset_console_color,
    )


def evaluate_expression(expression):
    return core_evaluate_expression(expression)


def render_ascii_art(prompt, style="auto", width=48):
    return core_render_ascii_art(prompt, style=style, width=width)


def extract_math_expression(user_message):
    return core_extract_math_expression(user_message)


def detect_time_tool_call(user_message):
    return core_detect_time_tool_call(user_message, timezone_aliases=TIMEZONE_ALIASES)


def extract_workspace_path_hint(user_message):
    return core_extract_workspace_path_hint(user_message)


def extract_preview_id_from_text(user_message):
    return core_extract_preview_id_from_text(user_message)


def detect_pending_file_edit_tool_call(user_message, execution_context=None):
    return core_detect_pending_file_edit_tool_call(
        user_message,
        execution_context=execution_context,
        get_execution_session_id_fn=get_execution_session_id,
        extract_preview_id_from_text_fn=extract_preview_id_from_text,
        select_pending_file_edit_fn=select_pending_file_edit,
    )


def detect_file_tool_call(user_message):
    return core_detect_file_tool_call(user_message, extract_workspace_path_hint_fn=extract_workspace_path_hint)


def detect_git_workspace_tool_call(user_message):
    return core_detect_git_workspace_tool_call(user_message, extract_workspace_path_hint_fn=extract_workspace_path_hint)


def detect_project_validation_tool_call(user_message):
    return core_detect_project_validation_tool_call(user_message, extract_workspace_path_hint_fn=extract_workspace_path_hint)


def detect_background_task_tool_call(user_message):
    return core_detect_background_task_tool_call(user_message)


def detect_ascii_art_tool_call(user_message):
    return core_detect_ascii_art_tool_call(user_message)


def detect_cmd_command_tool_call(user_message):
    return core_detect_cmd_command_tool_call(user_message)


def detect_symbol_navigation_tool_call(user_message):
    return core_detect_symbol_navigation_tool_call(
        user_message,
        extract_workspace_path_hint_fn=extract_workspace_path_hint,
    )


def detect_conversation_memory_tool_call(user_message):
    return core_detect_conversation_memory_tool_call(user_message)


def detect_iguana_inspection_tool_call(user_message):
    return core_detect_iguana_inspection_tool_call(user_message, app_name=APP_NAME)


def detect_search_tool_call(user_message):
    return core_detect_search_tool_call(user_message, clean_search_query_fn=clean_search_query)


def detect_semantic_code_search_tool_call(user_message):
    return core_detect_semantic_code_search_tool_call(user_message)


def detect_parallel_research_tool_call(user_message):
    return core_detect_parallel_research_tool_call(
        user_message,
        max_research_sources=MAX_RESEARCH_SOURCES,
    )


def collect_tool_router_candidates(user_message, execution_context=None):
    return core_collect_tool_router_candidates(
        user_message,
        execution_context=execution_context,
        detect_pending_file_edit_tool_call_fn=detect_pending_file_edit_tool_call,
        extract_math_expression_fn=extract_math_expression,
        detector_specs=[
            (detect_time_tool_call, 95, "time request detected"),
            (detect_git_workspace_tool_call, 94, "git workspace request detected"),
            (detect_iguana_inspection_tool_call, 92, "runtime inspection request detected"),
            (detect_background_task_tool_call, 90, "background task request detected"),
            (detect_cmd_command_tool_call, 90, "approved CMD command request detected"),
            (detect_ascii_art_tool_call, 87, "ascii artwork request detected"),
            (detect_project_validation_tool_call, 89, "project validation request detected"),
            (detect_file_tool_call, 88, "file read request detected"),
            (detect_symbol_navigation_tool_call, 86, "symbol navigation request detected"),
            (detect_semantic_code_search_tool_call, 84, "semantic code request detected"),
            (detect_conversation_memory_tool_call, 82, "memory search request detected"),
            (detect_parallel_research_tool_call, 80, "multi-source research request detected"),
            (detect_factual_mid_search_tool_call, 74, "factual uncertainty request detected"),
            (detect_search_tool_call, 72, "explicit web search request detected"),
        ],
    )


def score_tool_router_candidate(candidate, user_message, active_milestone=None):
    return core_score_tool_router_candidate(
        candidate,
        user_message,
        active_milestone=active_milestone,
        normalize_code_search_text_fn=normalize_code_search_text,
    )


def plan_tool_call(user_message, execution_context=None, workflow_plan=None, completed_workflow_steps=0):
    return core_plan_tool_call(
        user_message,
        execution_context=execution_context,
        workflow_plan=workflow_plan,
        completed_workflow_steps=completed_workflow_steps,
        collect_tool_router_candidates_fn=collect_tool_router_candidates,
        get_active_workflow_milestone_fn=get_active_workflow_milestone,
        score_tool_router_candidate_fn=score_tool_router_candidate,
    )


def build_tool_answer(tool_name, tool_result):
    return core_build_tool_answer(tool_name, tool_result)


def build_tool_followup_messages(messages, tool_name, tool_result):
    return core_build_tool_followup_messages(messages, tool_name, tool_result)


def answer_from_tool_result(messages, tool_name, tool_result):
    return core_answer_from_tool_result(
        messages,
        tool_name,
        tool_result,
        generate_response_text_fn=generate_response_text,
        parse_tool_call_fn=parse_tool_call,
        is_unhelpful_response_fn=is_unhelpful_response,
        build_tool_answer_fn=build_tool_answer,
        build_tool_followup_messages_fn=build_tool_followup_messages,
    )


def build_tool_call_signature(tool_call):
    return core_build_tool_call_signature(tool_call)


def normalize_parallel_tool_calls(tool_calls):
    return core_normalize_parallel_tool_calls(
        tool_calls,
        max_parallel_tool_calls=MAX_PARALLEL_TOOL_CALLS,
        tool_definitions=TOOL_DEFINITIONS,
        parallel_tool_allowlist=PARALLEL_TOOL_ALLOWLIST,
        build_tool_call_signature_fn=build_tool_call_signature,
    )


def filter_seen_tool_call(planned_tool_call, seen_tool_calls):
    return core_filter_seen_tool_call(
        planned_tool_call,
        seen_tool_calls,
        build_tool_call_signature_fn=build_tool_call_signature,
    )


def append_tool_exchanges(messages, planned_tool_call, tool_traces):
    return core_append_tool_exchanges(messages, planned_tool_call, tool_traces)


def build_tool_trace_followup_messages(messages, planned_tool_call, tool_traces):
    return core_build_tool_trace_followup_messages(
        messages,
        planned_tool_call,
        tool_traces,
        append_tool_exchanges_fn=append_tool_exchanges,
    )


def format_parallel_tool_result(tool_traces):
    return core_format_parallel_tool_result(tool_traces)


def answer_from_tool_traces(messages, planned_tool_call, tool_traces):
    return core_answer_from_tool_traces(
        messages,
        planned_tool_call,
        tool_traces,
        answer_from_tool_result_fn=answer_from_tool_result,
        generate_response_text_fn=generate_response_text,
        build_tool_trace_followup_messages_fn=build_tool_trace_followup_messages,
        parse_tool_call_fn=parse_tool_call,
        is_unhelpful_response_fn=is_unhelpful_response,
        format_parallel_tool_result_fn=format_parallel_tool_result,
    )


def get_primary_tool_used(tool_trace):
    return core_get_primary_tool_used(tool_trace)


def build_augmented_messages(
    messages,
    user_message,
    extra_system_messages=None,
    remaining_steps=MAX_TOOL_STEPS,
    force_direct_answer=False,
    workflow_plan=None,
    completed_workflow_steps=0,
    execution_context=None,
):
    return core_build_augmented_messages(
        messages,
        user_message,
        extra_system_messages=extra_system_messages,
        remaining_steps=remaining_steps,
        force_direct_answer=force_direct_answer,
        workflow_plan=workflow_plan,
        completed_workflow_steps=completed_workflow_steps,
        execution_context=execution_context,
        max_tool_steps=MAX_TOOL_STEPS,
        get_active_workflow_milestone_fn=get_active_workflow_milestone,
        build_retrieval_context_message_fn=build_retrieval_context_message,
        format_workflow_plan_context_fn=format_workflow_plan_context,
    )


def append_tool_exchange(messages, planned_tool_call, tool_result=None, tool_error=None):
    return core_append_tool_exchange(
        messages,
        planned_tool_call,
        tool_result=tool_result,
        tool_error=tool_error,
    )


def normalize_final_response(response_text):
    return core_normalize_final_response(
        response_text,
        extract_direct_answer_fn=extract_direct_answer,
        build_response_payload_fn=build_response_payload,
    )


def emit_tool_event(tool_event_callback, event_payload):
    return core_emit_tool_event(tool_event_callback, event_payload)


def run_assistant_turn_detailed(messages, extra_system_messages=None, tool_event_callback=None, turn_context=None):
    return core_run_assistant_turn_detailed(
        messages,
        extra_system_messages=extra_system_messages,
        tool_event_callback=tool_event_callback,
        turn_context=turn_context,
        max_tool_steps=MAX_TOOL_STEPS,
        max_workflow_tool_steps=MAX_WORKFLOW_TOOL_STEPS,
        detect_malicious_request_category_fn=detect_malicious_request_category,
        is_system_prompt_question_fn=is_system_prompt_question,
        build_system_prompt_refusal_fn=build_system_prompt_refusal,
        is_app_version_question_fn=is_app_version_question,
        build_app_version_response_fn=build_app_version_response,
        build_malicious_request_refusal_fn=build_malicious_request_refusal,
        is_coding_request_fn=is_coding_request,
        generate_coding_response_fn=generate_coding_response,
        build_augmented_messages_fn=build_augmented_messages,
        should_use_workflow_planner_fn=should_use_workflow_planner,
        build_workflow_plan_fn=build_workflow_plan,
        plan_tool_call_fn=plan_tool_call,
        generate_response_text_fn=generate_response_text,
        parse_tool_call_fn=parse_tool_call,
        infer_tool_call_from_response_text_fn=infer_tool_call_from_response_text,
        normalize_final_response_fn=normalize_final_response,
        get_primary_tool_used_fn=get_primary_tool_used,
        filter_seen_tool_call_fn=filter_seen_tool_call,
        show_tool_status_fn=show_tool_status,
        execute_planned_tool_call_fn=execute_planned_tool_call,
        answer_from_tool_result_fn=answer_from_tool_result,
        advance_workflow_progress_fn=advance_workflow_progress,
        append_tool_exchanges_fn=append_tool_exchanges,
        emit_tool_event_fn=emit_tool_event,
        poll_background_task_updates_fn=poll_background_task_updates,
    )


# Workspace state, memory, and preview wrappers
def resolve_workspace_path(path_value):
    return core_resolve_workspace_path(path_value, workspace_root=WORKSPACE_ROOT)


def format_workspace_path(resolved_path):
    return core_format_workspace_path(resolved_path, workspace_root=WORKSPACE_ROOT)


def inspect_git_workspace(path=".", include_diff=True, include_history=False):
    return core_inspect_git_workspace(
        path=path,
        include_diff=include_diff,
        include_history=include_history,
        workspace_root=WORKSPACE_ROOT,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        max_git_diff_lines=MAX_GIT_DIFF_LINES,
        max_git_history_entries=MAX_GIT_HISTORY_ENTRIES,
    )


def collect_search_files(base_path):
    return core_collect_search_files(
        base_path,
        is_ignored_workspace_path_fn=is_ignored_workspace_path,
        max_workspace_search_files=MAX_WORKSPACE_SEARCH_FILES,
    )


def read_searchable_text(file_path):
    return core_read_searchable_text(file_path, max_file_chars=MAX_FILE_CHARS)


def strip_html_to_text(raw_html):
    return core_strip_html_to_text(raw_html)


def is_ignored_workspace_path(candidate_path):
    return core_is_ignored_workspace_path(
        candidate_path,
        workspace_root=WORKSPACE_ROOT,
        ignored_workspace_parts=IGNORED_WORKSPACE_PARTS,
    )


def extract_query_terms(query):
    return core_extract_query_terms(query)


def normalize_code_search_text(text):
    return core_normalize_code_search_text(text)


def build_semantic_term_variants(term):
    return core_build_semantic_term_variants(term, normalize_code_search_text_fn=normalize_code_search_text)


def build_semantic_query_profile(query):
    return core_build_semantic_query_profile(
        query,
        extract_query_terms_fn=extract_query_terms,
        semantic_code_concepts=SEMANTIC_CODE_CONCEPTS,
        normalize_code_search_text_fn=normalize_code_search_text,
        build_semantic_term_variants_fn=build_semantic_term_variants,
    )


def split_semantic_code_blocks(file_text):
    return core_split_semantic_code_blocks(file_text, MAX_SEMANTIC_BLOCK_LINES)


def ensure_runtime_root():
    return core_ensure_runtime_root(RUNTIME_ROOT)


def ensure_state_root():
    return core_ensure_state_root(STATE_ROOT, SESSION_ARCHIVE_DIR)


def get_execution_session_id(execution_context):
    return core_get_execution_session_id(execution_context)


def normalize_boolean_argument(value, default=False):
    return core_normalize_boolean_argument(value, default=default)


def load_note_list(file_path, max_items):
    return core_load_note_list(file_path, max_items, ensure_state_root=ensure_state_root)


def save_note_list(file_path, notes, max_items):
    return core_save_note_list(file_path, notes, max_items, ensure_state_root=ensure_state_root)


def load_profile_notes():
    return core_load_profile_notes(
        PROFILE_NOTES_FILE,
        MAX_LONG_TERM_USER_NOTES,
        ensure_state_root=ensure_state_root,
    )


def save_profile_notes(notes):
    return core_save_profile_notes(
        PROFILE_NOTES_FILE,
        notes,
        MAX_LONG_TERM_USER_NOTES,
        ensure_state_root=ensure_state_root,
    )


def clear_profile_notes():
    return core_clear_profile_notes(
        PROFILE_NOTES_FILE,
        MAX_LONG_TERM_USER_NOTES,
        ensure_state_root=ensure_state_root,
    )


def load_project_memory_notes():
    return core_load_project_memory_notes(
        PROJECT_MEMORY_FILE,
        MAX_LONG_TERM_PROJECT_NOTES,
        ensure_state_root=ensure_state_root,
    )


def save_project_memory_notes(notes):
    return core_save_project_memory_notes(
        PROJECT_MEMORY_FILE,
        notes,
        MAX_LONG_TERM_PROJECT_NOTES,
        ensure_state_root=ensure_state_root,
    )


def clear_project_memory_notes():
    return core_clear_project_memory_notes(
        PROJECT_MEMORY_FILE,
        MAX_LONG_TERM_PROJECT_NOTES,
        ensure_state_root=ensure_state_root,
    )


def load_session_memory_index():
    return core_load_session_memory_index(
        SESSION_MEMORY_INDEX_FILE,
        MAX_LONG_TERM_SESSION_SUMMARIES,
        ensure_state_root=ensure_state_root,
        trim_inspection_text=trim_inspection_text,
    )


def save_session_memory_index(state):
    return core_save_session_memory_index(
        state,
        SESSION_MEMORY_INDEX_FILE,
        MAX_LONG_TERM_SESSION_SUMMARIES,
        ensure_state_root=ensure_state_root,
    )


def clear_session_memory_index():
    return core_clear_session_memory_index(
        SESSION_MEMORY_INDEX_FILE,
        MAX_LONG_TERM_SESSION_SUMMARIES,
        ensure_state_root=ensure_state_root,
    )


def clear_all_long_term_memory():
    return core_clear_all_long_term_memory(
        PROFILE_NOTES_FILE,
        PROJECT_MEMORY_FILE,
        SESSION_MEMORY_INDEX_FILE,
        MAX_LONG_TERM_USER_NOTES,
        MAX_LONG_TERM_PROJECT_NOTES,
        MAX_LONG_TERM_SESSION_SUMMARIES,
        ensure_state_root=ensure_state_root,
    )


def extract_profile_notes_from_text(user_message):
    return core_extract_profile_notes_from_text(user_message)


def extract_project_memory_notes_from_text(user_message):
    return core_extract_project_memory_notes_from_text(user_message)


def extract_memory_topics(*texts):
    return core_extract_memory_topics(
        *texts,
        extract_query_terms_fn=extract_query_terms,
        research_stopwords=RESEARCH_STOPWORDS,
    )


def update_long_term_memory(session_id, user_message, assistant_response=None):
    return core_update_long_term_memory(
        session_id,
        user_message,
        assistant_response=assistant_response,
        load_profile_notes_fn=load_profile_notes,
        save_profile_notes_fn=save_profile_notes,
        load_project_memory_notes_fn=load_project_memory_notes,
        save_project_memory_notes_fn=save_project_memory_notes,
        load_session_memory_index_fn=load_session_memory_index,
        save_session_memory_index_fn=save_session_memory_index,
        build_response_payload_fn=build_response_payload,
        trim_inspection_text=trim_inspection_text,
        extract_query_terms_fn=extract_query_terms,
        research_stopwords=RESEARCH_STOPWORDS,
        max_long_term_session_summaries=MAX_LONG_TERM_SESSION_SUMMARIES,
    )


def build_long_term_memory_context_messages():
    return core_build_long_term_memory_context_messages(
        load_profile_notes_fn=load_profile_notes,
        load_project_memory_notes_fn=load_project_memory_notes,
        load_session_memory_index_fn=load_session_memory_index,
    )


def get_long_term_memory_stats():
    return core_get_long_term_memory_stats(
        load_profile_notes_fn=load_profile_notes,
        load_project_memory_notes_fn=load_project_memory_notes,
        load_session_memory_index_fn=load_session_memory_index,
    )


def load_pending_file_edit_state():
    return core_load_pending_file_edit_state(
        ensure_runtime_root_fn=ensure_runtime_root,
        pending_file_edit_store=PENDING_FILE_EDIT_STORE,
        pending_file_edit_version=PENDING_FILE_EDIT_VERSION,
        max_pending_file_edits=MAX_PENDING_FILE_EDITS,
    )


def save_pending_file_edit_state(state):
    return core_save_pending_file_edit_state(
        state,
        ensure_runtime_root_fn=ensure_runtime_root,
        pending_file_edit_store=PENDING_FILE_EDIT_STORE,
    )


def build_file_diff_preview(path_value, old_text, new_text, exists_before):
    return core_build_file_diff_preview(path_value, old_text, new_text, exists_before)


def build_directory_diff_preview(path_value):
    return core_build_directory_diff_preview(path_value)


def clip_diff_preview(diff_text):
    return core_clip_diff_preview(
        diff_text,
        max_diff_preview_lines=MAX_DIFF_PREVIEW_LINES,
        max_diff_preview_chars=MAX_DIFF_PREVIEW_CHARS,
    )


def select_pending_file_edit(preview_id=None, session_id=None):
    return core_select_pending_file_edit(
        preview_id=preview_id,
        session_id=session_id,
        load_pending_file_edit_state_fn=load_pending_file_edit_state,
    )


def build_pending_preview_id(session_id, relative_path, payload_marker):
    return core_build_pending_preview_id(session_id, relative_path, payload_marker)


def preview_file_edit(path, content, execution_context=None):
    return core_preview_file_edit(
        path,
        content,
        execution_context=execution_context,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        max_write_chars=MAX_WRITE_CHARS,
        get_execution_session_id_fn=get_execution_session_id,
        load_pending_file_edit_state_fn=load_pending_file_edit_state,
        save_pending_file_edit_state_fn=save_pending_file_edit_state,
        build_file_diff_preview_fn=build_file_diff_preview,
        validate_workspace_preview_fn=validate_workspace_preview,
        build_pending_preview_id_fn=build_pending_preview_id,
        max_pending_file_edits=MAX_PENDING_FILE_EDITS,
        format_validation_results_fn=format_validation_results,
        clip_diff_preview_fn=clip_diff_preview,
    )


def preview_cmd_command(command, path=".", execution_context=None):
    return core_preview_cmd_command(
        command,
        path=path,
        execution_context=execution_context,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        max_cmd_command_chars=MAX_CMD_COMMAND_CHARS,
        get_execution_session_id_fn=get_execution_session_id,
        load_pending_file_edit_state_fn=load_pending_file_edit_state,
        save_pending_file_edit_state_fn=save_pending_file_edit_state,
        build_pending_preview_id_fn=build_pending_preview_id,
        max_pending_file_edits=MAX_PENDING_FILE_EDITS,
        clip_diff_preview_fn=clip_diff_preview,
    )


def preview_directory_create(path, execution_context=None):
    return core_preview_directory_create(
        path,
        execution_context=execution_context,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        get_execution_session_id_fn=get_execution_session_id,
        load_pending_file_edit_state_fn=load_pending_file_edit_state,
        save_pending_file_edit_state_fn=save_pending_file_edit_state,
        build_directory_diff_preview_fn=build_directory_diff_preview,
        build_pending_preview_id_fn=build_pending_preview_id,
        max_pending_file_edits=MAX_PENDING_FILE_EDITS,
        format_validation_results_fn=format_validation_results,
        clip_diff_preview_fn=clip_diff_preview,
    )


def execute_pending_cmd_command(command, cwd):
    return core_execute_pending_cmd_command(
        command,
        cwd=cwd,
        max_execution_seconds=MAX_EXECUTION_SECONDS,
        trim_execution_output_fn=trim_execution_output,
    )


def apply_pending_file_edit(preview_id=None, execution_context=None):
    return core_apply_pending_file_edit(
        preview_id=preview_id,
        execution_context=execution_context,
        get_execution_session_id_fn=get_execution_session_id,
        select_pending_file_edit_fn=select_pending_file_edit,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        save_pending_file_edit_state_fn=save_pending_file_edit_state,
        execute_pending_cmd_command_fn=execute_pending_cmd_command,
    )


def discard_pending_file_edit(preview_id=None, execution_context=None):
    return core_discard_pending_file_edit(
        preview_id=preview_id,
        execution_context=execution_context,
        get_execution_session_id_fn=get_execution_session_id,
        select_pending_file_edit_fn=select_pending_file_edit,
        save_pending_file_edit_state_fn=save_pending_file_edit_state,
    )


# Code intelligence, retrieval, and research wrappers
def read_symbol_source_text(file_path):
    return core_read_symbol_source_text(file_path)


def is_supported_symbol_file(file_path):
    return core_is_supported_symbol_file(file_path, SUPPORTED_SYMBOL_FILE_SUFFIXES, is_ignored_workspace_path)


def detect_symbol_language(file_path):
    return core_detect_symbol_language(file_path, CSS_SYMBOL_FILE_SUFFIXES)


def build_symbol_definition(file_path, name, qualname, kind, line_number, end_line, language):
    return core_build_symbol_definition(
        file_path,
        name,
        qualname,
        kind,
        line_number,
        end_line,
        language,
        format_workspace_path,
    )


def collect_python_symbol_definitions(file_path, file_text):
    return core_collect_python_symbol_definitions(file_path, file_text, format_workspace_path)


def collect_javascript_symbol_definitions(file_path, file_text):
    return core_collect_javascript_symbol_definitions(
        file_path,
        file_text,
        CSS_SYMBOL_FILE_SUFFIXES,
        format_workspace_path,
    )


def collect_stylesheet_symbol_definitions(file_path, file_text):
    return core_collect_stylesheet_symbol_definitions(file_path, file_text, format_workspace_path)


def collect_workspace_symbol_definitions(base_path):
    return core_collect_workspace_symbol_definitions(
        base_path,
        collect_search_files=collect_search_files,
        is_supported_symbol_file_fn=is_supported_symbol_file,
        read_symbol_source_text_fn=read_symbol_source_text,
        format_workspace_path=format_workspace_path,
        css_symbol_file_suffixes=CSS_SYMBOL_FILE_SUFFIXES,
    )


def collect_python_symbol_references(file_path, file_text, symbol_name):
    return core_collect_python_symbol_references(file_path, file_text, symbol_name)


def collect_text_symbol_references(file_text, symbol_name):
    return core_collect_text_symbol_references(file_text, symbol_name)


def extract_called_symbol_name(node):
    return core_extract_called_symbol_name(node)


def collect_python_symbol_relationships(file_path, file_text):
    return core_collect_python_symbol_relationships(file_path, file_text, format_workspace_path)


def extract_javascript_call_names(block_text):
    return core_extract_javascript_call_names(block_text)


def collect_javascript_symbol_relationships(file_path, file_text):
    return core_collect_javascript_symbol_relationships(
        file_path,
        file_text,
        CSS_SYMBOL_FILE_SUFFIXES,
        format_workspace_path,
    )


def collect_file_symbol_definitions(file_path, file_text):
    suffix = file_path.suffix.lower()
    if suffix == ".py":
        return collect_python_symbol_definitions(file_path, file_text)
    if suffix in CSS_SYMBOL_FILE_SUFFIXES:
        return collect_stylesheet_symbol_definitions(file_path, file_text)
    return collect_javascript_symbol_definitions(file_path, file_text)


def collect_file_symbol_relationships(file_path, file_text):
    suffix = file_path.suffix.lower()
    if suffix == ".py":
        return collect_python_symbol_relationships(file_path, file_text)
    if suffix in JAVASCRIPT_SYMBOL_FILE_SUFFIXES:
        return collect_javascript_symbol_relationships(file_path, file_text)
    return []


def collect_workspace_symbol_relationships(base_path):
    return core_collect_workspace_symbol_relationships(
        base_path,
        collect_search_files=collect_search_files,
        is_supported_symbol_file_fn=is_supported_symbol_file,
        read_symbol_source_text_fn=read_symbol_source_text,
        format_workspace_path=format_workspace_path,
        javascript_symbol_file_suffixes=JAVASCRIPT_SYMBOL_FILE_SUFFIXES,
        css_symbol_file_suffixes=CSS_SYMBOL_FILE_SUFFIXES,
    )


def collect_style_symbol_usages(base_path, normalized_symbol):
    return core_collect_style_symbol_usages(
        base_path,
        normalized_symbol,
        collect_search_files=collect_search_files,
        read_symbol_source_text_fn=read_symbol_source_text,
        format_workspace_path=format_workspace_path,
        trim_inspection_text=trim_inspection_text,
        supported_symbol_file_suffixes=SUPPORTED_SYMBOL_FILE_SUFFIXES,
        max_symbol_references=MAX_SYMBOL_REFERENCES,
    )


def rank_symbol_matches(symbol_definitions, normalized_symbol):
    return core_rank_symbol_matches(symbol_definitions, normalized_symbol, MAX_SYMBOL_SUGGESTIONS)


def build_symbol_relationship_report(matching_definitions, symbol_relationships, normalized_symbol):
    return core_build_symbol_relationship_report(
        matching_definitions,
        symbol_relationships,
        normalized_symbol,
        MAX_SYMBOL_RELATIONSHIPS,
    )


def inspect_code_symbol(symbol, path=".", include_references=False, include_relationships=False):
    return core_inspect_code_symbol(
        symbol,
        path=path,
        include_references=include_references,
        include_relationships=include_relationships,
        resolve_workspace_path=resolve_workspace_path,
        format_workspace_path=format_workspace_path,
        normalize_boolean_argument=normalize_boolean_argument,
        collect_search_files=collect_search_files,
        is_ignored_workspace_path=is_ignored_workspace_path,
        trim_inspection_text=trim_inspection_text,
        supported_symbol_file_suffixes=SUPPORTED_SYMBOL_FILE_SUFFIXES,
        css_symbol_file_suffixes=CSS_SYMBOL_FILE_SUFFIXES,
        javascript_symbol_file_suffixes=JAVASCRIPT_SYMBOL_FILE_SUFFIXES,
        max_symbol_definitions=MAX_SYMBOL_DEFINITIONS,
        max_symbol_suggestions=MAX_SYMBOL_SUGGESTIONS,
        max_symbol_references=MAX_SYMBOL_REFERENCES,
        max_symbol_relationships=MAX_SYMBOL_RELATIONSHIPS,
    )


def load_session_archive_records():
    return core_load_session_archive_records(
        ensure_state_root=ensure_state_root,
        session_archive_dir=SESSION_ARCHIVE_DIR,
        trim_inspection_text=trim_inspection_text,
    )


def normalize_conversation_memory_limit(max_results):
    return core_normalize_conversation_memory_limit(max_results, MAX_CONVERSATION_MEMORY_RESULTS)


def search_conversation_memory(query, session_id=None, max_results=MAX_CONVERSATION_MEMORY_RESULTS, execution_context=None):
    return core_search_conversation_memory(
        query,
        session_id=session_id,
        max_results=max_results,
        execution_context=execution_context,
        max_conversation_memory_results=MAX_CONVERSATION_MEMORY_RESULTS,
        max_conversation_memory_excerpt_chars=MAX_CONVERSATION_MEMORY_EXCERPT_CHARS,
        get_execution_session_id_fn=get_execution_session_id,
        build_semantic_query_profile_fn=build_semantic_query_profile,
        score_semantic_text_fn=score_semantic_text,
        normalize_code_search_text_fn=normalize_code_search_text,
        load_profile_notes_fn=load_profile_notes,
        load_project_memory_notes_fn=load_project_memory_notes,
        load_session_memory_index_fn=load_session_memory_index,
        load_session_archive_records_fn=load_session_archive_records,
        trim_inspection_text=trim_inspection_text,
        build_response_payload_fn=build_response_payload,
    )


def load_workspace_semantic_index_state():
    return core_load_workspace_semantic_index_state(
        ensure_runtime_root=ensure_runtime_root,
        workspace_semantic_index_file=WORKSPACE_SEMANTIC_INDEX_FILE,
        workspace_semantic_index_version=WORKSPACE_SEMANTIC_INDEX_VERSION,
    )


def save_workspace_semantic_index_state(index_state):
    return core_save_workspace_semantic_index_state(
        index_state,
        ensure_runtime_root=ensure_runtime_root,
        workspace_semantic_index_file=WORKSPACE_SEMANTIC_INDEX_FILE,
    )


def build_workspace_semantic_index_entry(file_path, searchable_text):
    return core_build_workspace_semantic_index_entry(
        file_path,
        searchable_text,
        format_workspace_path=format_workspace_path,
        split_semantic_code_blocks_fn=split_semantic_code_blocks,
        normalize_code_search_text_fn=normalize_code_search_text,
        infer_workspace_file_role_fn=infer_workspace_file_role,
        collect_symbol_definitions_fn=collect_file_symbol_definitions,
        collect_symbol_relationships_fn=collect_file_symbol_relationships,
        semantic_code_concepts=SEMANTIC_CODE_CONCEPTS,
    )


def get_workspace_semantic_index():
    return core_get_workspace_semantic_index(
        load_workspace_semantic_index_state_fn=load_workspace_semantic_index_state,
        save_workspace_semantic_index_state_fn=save_workspace_semantic_index_state,
        build_workspace_semantic_index_entry_fn=build_workspace_semantic_index_entry,
        collect_search_files=collect_search_files,
        workspace_root=WORKSPACE_ROOT,
        format_workspace_path=format_workspace_path,
        read_searchable_text=read_searchable_text,
    )


def load_topic_dossier_cache_state():
    ensure_runtime_root()
    if not TOPIC_DOSSIER_CACHE_FILE.is_file():
        return {}

    try:
        cache_state = json.loads(TOPIC_DOSSIER_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    if not isinstance(cache_state, dict) or cache_state.get("version") != TOPIC_DOSSIER_CACHE_VERSION:
        return {}

    topic_entries = cache_state.get("topics", {})
    if not isinstance(topic_entries, dict):
        return {}
    return topic_entries


def save_topic_dossier_cache_state(cache_key, cache_entry):
    ensure_runtime_root()
    topic_entries = load_topic_dossier_cache_state()
    topic_entries.pop(cache_key, None)
    topic_entries[cache_key] = cache_entry

    while len(topic_entries) > MAX_TOPIC_DOSSIER_CACHE_ENTRIES:
        oldest_key = next(iter(topic_entries))
        topic_entries.pop(oldest_key, None)

    TOPIC_DOSSIER_CACHE_FILE.write_text(
        json.dumps(
            {
                "version": TOPIC_DOSSIER_CACHE_VERSION,
                "topics": topic_entries,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return topic_entries


def is_semantic_index_entry_in_scope(indexed_path, resolved_path):
    return core_is_semantic_index_entry_in_scope(indexed_path, resolved_path, WORKSPACE_ROOT)


def score_semantic_text(raw_text, normalized_text, direct_terms, expanded_terms, active_concepts):
    return core_score_semantic_text(
        raw_text,
        normalized_text,
        direct_terms,
        expanded_terms,
        active_concepts,
        SEMANTIC_CODE_CONCEPTS,
    )


def build_semantic_excerpt_lines(start_line, block_text, direct_terms, expanded_terms, active_concepts):
    return core_build_semantic_excerpt_lines(
        start_line,
        block_text,
        direct_terms,
        expanded_terms,
        active_concepts,
        score_semantic_text_fn=score_semantic_text,
        normalize_code_search_text_fn=normalize_code_search_text,
        max_semantic_snippet_lines=MAX_SEMANTIC_SNIPPET_LINES,
    )


def semantic_code_search(query, path="."):
    return core_semantic_code_search(
        query,
        path=path,
        resolve_workspace_path=resolve_workspace_path,
        format_workspace_path=format_workspace_path,
        build_semantic_query_profile_fn=build_semantic_query_profile,
        get_workspace_semantic_index_fn=get_workspace_semantic_index,
        is_semantic_index_entry_in_scope_fn=is_semantic_index_entry_in_scope,
        normalize_code_search_text_fn=normalize_code_search_text,
        score_semantic_text_fn=score_semantic_text,
        build_semantic_excerpt_lines_fn=build_semantic_excerpt_lines,
        max_semantic_code_results=MAX_SEMANTIC_CODE_RESULTS,
    )


def should_attach_workspace_context(user_message):
    return core_should_attach_workspace_context(user_message)


def infer_workspace_file_role(file_path, file_text):
    return core_infer_workspace_file_role(file_path, file_text)


def build_workspace_snippet(file_path, file_text, query_terms):
    return core_build_workspace_snippet(file_path, file_text, query_terms, format_workspace_path)


def is_documentation_file(file_path):
    return core_is_documentation_file(file_path, DOCUMENTATION_FILE_SUFFIXES)


def build_documentation_snippet(file_path, file_text, query_terms):
    return core_build_documentation_snippet(
        file_path,
        file_text,
        query_terms,
        format_workspace_path,
        MAX_DOC_SNIPPET_LINES,
    )


def retrieve_workspace_context(query, base_path=None):
    return core_retrieve_workspace_context(
        query,
        workspace_root=WORKSPACE_ROOT,
        get_workspace_semantic_index_fn=get_workspace_semantic_index,
        is_semantic_index_entry_in_scope_fn=is_semantic_index_entry_in_scope,
        build_semantic_query_profile_fn=build_semantic_query_profile,
        build_hashed_embedding_vector_fn=core_build_hashed_embedding_vector,
        cosine_similarity_fn=core_cosine_similarity,
        score_semantic_text_fn=score_semantic_text,
        normalize_code_search_text_fn=normalize_code_search_text,
        build_semantic_excerpt_lines_fn=build_semantic_excerpt_lines,
        max_retrieval_results=MAX_RETRIEVAL_RESULTS,
        max_retrieval_snippets=MAX_RETRIEVAL_SNIPPETS,
        max_retrieval_context_chars=MAX_RETRIEVAL_CONTEXT_CHARS,
        base_path=base_path,
    )


def retrieve_documentation_context(query, base_path=None):
    return core_retrieve_documentation_context(
        query,
        extract_query_terms=extract_query_terms,
        collect_search_files=collect_search_files,
        read_searchable_text=read_searchable_text,
        format_workspace_path=format_workspace_path,
        documentation_file_suffixes=DOCUMENTATION_FILE_SUFFIXES,
        max_doc_snippet_lines=MAX_DOC_SNIPPET_LINES,
        max_document_context_results=MAX_DOCUMENT_CONTEXT_RESULTS,
        max_context_bundle_chars=MAX_CONTEXT_BUNDLE_CHARS,
        workspace_root=WORKSPACE_ROOT,
        base_path=base_path,
    )


def collect_recent_tool_activities(messages):
    return core_collect_recent_tool_activities(messages, MAX_RECENT_ACTIVITY_CONTEXT_ITEMS)


def build_recent_activity_context(messages, query):
    return core_build_recent_activity_context(
        messages,
        query,
        extract_query_terms=extract_query_terms,
        max_recent_activity_context_items=MAX_RECENT_ACTIVITY_CONTEXT_ITEMS,
    )


def clip_context_bundle(bundle_text):
    return core_clip_context_bundle(bundle_text, MAX_CONTEXT_BUNDLE_CHARS)


def build_retrieval_context_message(messages, user_message, execution_context=None):
    return core_build_retrieval_context_message(
        messages,
        user_message,
        should_attach_workspace_context_fn=should_attach_workspace_context,
        semantic_code_search_fn=semantic_code_search,
        retrieve_workspace_context_fn=retrieve_workspace_context,
        retrieve_documentation_context_fn=retrieve_documentation_context,
        search_conversation_memory_fn=search_conversation_memory,
        build_recent_activity_context_fn=build_recent_activity_context,
        clip_context_bundle_fn=clip_context_bundle,
        max_context_bundles=MAX_CONTEXT_BUNDLES,
        load_topic_dossier_cache_fn=load_topic_dossier_cache_state,
        save_topic_dossier_cache_fn=save_topic_dossier_cache_state,
        execution_context=execution_context,
    )


def build_workspace_context_message(user_message):
    return core_build_workspace_context_message(
        user_message,
        should_attach_workspace_context_fn=should_attach_workspace_context,
        retrieve_workspace_context_fn=retrieve_workspace_context,
    )


def format_search_entries(entries):
    return core_format_search_entries(entries, MAX_SEARCH_RESULTS)


def search_duckduckgo_instant_entries(query):
    return core_search_duckduckgo_instant_entries(query, max_search_results=MAX_SEARCH_RESULTS)


def search_duckduckgo_instant(query):
    return core_search_duckduckgo_instant(query, max_search_results=MAX_SEARCH_RESULTS)


def search_duckduckgo_html_entries(query):
    return core_search_duckduckgo_html_entries(
        query,
        max_search_results=MAX_SEARCH_RESULTS,
        max_fetch_bytes=MAX_FETCH_BYTES,
        strip_html_to_text_fn=strip_html_to_text,
    )


def search_duckduckgo_html(query):
    return core_search_duckduckgo_html(
        query,
        max_search_results=MAX_SEARCH_RESULTS,
        max_fetch_bytes=MAX_FETCH_BYTES,
        strip_html_to_text_fn=strip_html_to_text,
    )


def search_public_web_entries(query):
    return core_search_public_web_entries(
        query,
        max_search_results=MAX_SEARCH_RESULTS,
        max_fetch_bytes=MAX_FETCH_BYTES,
        strip_html_to_text_fn=strip_html_to_text,
    )


def normalize_max_sources(max_sources):
    return core_normalize_max_sources(
        max_sources,
        max_research_sources=MAX_RESEARCH_SOURCES,
        max_search_results=MAX_SEARCH_RESULTS,
    )


def parallel_research(query, max_sources=MAX_RESEARCH_SOURCES):
    return core_parallel_research(
        query,
        max_sources=max_sources,
        app_name=APP_NAME,
        research_stopwords=RESEARCH_STOPWORDS,
        contradiction_term_groups=CONTRADICTION_TERM_GROUPS,
        max_search_results=MAX_SEARCH_RESULTS,
        max_fetch_bytes=MAX_FETCH_BYTES,
        max_research_sources=MAX_RESEARCH_SOURCES,
        max_research_freshness_signals=MAX_RESEARCH_FRESHNESS_SIGNALS,
        max_research_excerpt_chars=MAX_RESEARCH_EXCERPT_CHARS,
        max_research_sentences_per_source=MAX_RESEARCH_SENTENCES_PER_SOURCE,
        max_research_comparison_notes=MAX_RESEARCH_COMPARISON_NOTES,
        max_research_semantic_context_chars=MAX_RESEARCH_SEMANTIC_CONTEXT_CHARS,
        strip_html_to_text_fn=strip_html_to_text,
        generate_response_text_fn=generate_response_text,
        build_response_payload_fn=build_response_payload,
        parse_tool_call_fn=parse_tool_call,
        is_unhelpful_response_fn=is_unhelpful_response,
    )


def extract_text_urls(text, max_items=MAX_TOOL_ACTIVITY_URLS):
    return core_extract_text_urls(text, max_items=max_items)


def extract_workspace_result_paths(text, max_items=MAX_TOOL_ACTIVITY_URLS):
    return core_extract_workspace_result_paths(text, max_items=max_items)


def fetch_public_web_content(url):
    return core_fetch_public_web_content(url, max_fetch_bytes=MAX_FETCH_BYTES)


def normalize_section_value(section_value):
    return core_normalize_section_value(section_value)


def browse_webpage(url, section=1):
    return core_browse_webpage(
        url,
        section=section,
        max_fetch_bytes=MAX_FETCH_BYTES,
        max_browser_links=MAX_BROWSER_LINKS,
        max_browser_section_chars=MAX_BROWSER_SECTION_CHARS,
        playwright_wait_ms=PLAYWRIGHT_WAIT_MS,
        playwright_scroll_pixels=PLAYWRIGHT_SCROLL_PIXELS,
        strip_html_to_text_fn=strip_html_to_text,
    )


# Tool execution and CLI entrypoints
def summarize_tool_activity(tool_name, arguments, tool_result):
    return core_summarize_tool_activity(
        tool_name,
        arguments,
        tool_result,
        app_name=APP_NAME,
        max_browser_links=MAX_BROWSER_LINKS,
        max_tool_activity_urls=MAX_TOOL_ACTIVITY_URLS,
        normalize_boolean_argument_fn=normalize_boolean_argument,
        extract_text_urls_fn=extract_text_urls,
        extract_workspace_result_paths_fn=extract_workspace_result_paths,
        normalize_section_value_fn=normalize_section_value,
    )


def trim_execution_output(output_text):
    return core_trim_execution_output(output_text, MAX_EXECUTION_OUTPUT_CHARS)


def validate_python_code(code):
    return core_validate_python_code(
        code,
        max_python_code_chars=MAX_PYTHON_CODE_CHARS,
        safe_python_imports=SAFE_PYTHON_IMPORTS,
    )


def execute_python_code(code):
    return core_execute_python_code(
        code,
        runtime_root=RUNTIME_ROOT,
        max_execution_seconds=MAX_EXECUTION_SECONDS,
        max_execution_output_chars=MAX_EXECUTION_OUTPUT_CHARS,
        max_python_code_chars=MAX_PYTHON_CODE_CHARS,
        safe_python_imports=SAFE_PYTHON_IMPORTS,
        python_executable=os.fspath(Path(sys.executable)),
    )


def manage_background_task(action, task_id="", command="", path=".", name="", tail_lines=80):
    return core_manage_background_task(
        action=action,
        task_id=task_id,
        command=command,
        path=path,
        name=name,
        tail_lines=tail_lines,
        background_task_store=BACKGROUND_TASK_STORE,
        background_task_log_dir=BACKGROUND_TASK_LOG_DIR,
        ensure_runtime_root_fn=ensure_runtime_root,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        max_background_tasks=MAX_BACKGROUND_TASKS,
        max_background_log_chars=MAX_BACKGROUND_LOG_CHARS,
    )


def poll_background_task_updates(previous_snapshot=None):
    return core_poll_background_task_updates(
        previous_snapshot=previous_snapshot,
        background_task_store=BACKGROUND_TASK_STORE,
        ensure_runtime_root_fn=ensure_runtime_root,
        max_background_tasks=MAX_BACKGROUND_TASKS,
        max_background_log_chars=MAX_BACKGROUND_LOG_CHARS,
    )


def execute_single_tool_trace(
    tool_name,
    arguments,
    batch_id=None,
    batch_index=None,
    batch_size=None,
    tool_event_callback=None,
    execution_context=None,
):
    return core_execute_single_tool_trace(
        tool_name,
        arguments,
        batch_id=batch_id,
        batch_index=batch_index,
        batch_size=batch_size,
        tool_event_callback=tool_event_callback,
        execution_context=execution_context,
        emit_tool_event_fn=emit_tool_event,
        execute_tool_fn=execute_tool,
        summarize_tool_activity_fn=summarize_tool_activity,
    )


def execute_parallel_tool_batch(tool_calls, batch_id, tool_event_callback=None, execution_context=None):
    return core_execute_parallel_tool_batch(
        tool_calls,
        batch_id,
        tool_event_callback=tool_event_callback,
        execution_context=execution_context,
        normalize_parallel_tool_calls_fn=normalize_parallel_tool_calls,
        execute_single_tool_trace_fn=execute_single_tool_trace,
        max_parallel_tool_calls=MAX_PARALLEL_TOOL_CALLS,
    )


def execute_planned_tool_call(planned_tool_call, batch_id=None, tool_event_callback=None, execution_context=None):
    return core_execute_planned_tool_call(
        planned_tool_call,
        batch_id=batch_id,
        tool_event_callback=tool_event_callback,
        execution_context=execution_context,
        execute_parallel_tool_batch_fn=execute_parallel_tool_batch,
        execute_single_tool_trace_fn=execute_single_tool_trace,
    )


def execute_tool(tool_name, arguments, execution_context=None):
    return core_execute_tool(
        tool_name,
        arguments,
        execution_context=execution_context,
        workspace_root=WORKSPACE_ROOT,
        max_file_chars=MAX_FILE_CHARS,
        max_directory_entries=MAX_DIRECTORY_ENTRIES,
        max_workspace_search_matches=MAX_WORKSPACE_SEARCH_MATCHES,
        max_write_chars=MAX_WRITE_CHARS,
        max_fetch_chars=MAX_FETCH_CHARS,
        max_search_results=MAX_SEARCH_RESULTS,
        max_research_sources=MAX_RESEARCH_SOURCES,
        max_conversation_memory_results=MAX_CONVERSATION_MEMORY_RESULTS,
        max_execution_seconds=MAX_EXECUTION_SECONDS,
        render_ascii_art_fn=render_ascii_art,
        evaluate_expression_fn=evaluate_expression,
        inspect_git_workspace_fn=inspect_git_workspace,
        run_project_validation_fn=run_project_validation,
        manage_background_task_fn=manage_background_task,
        resolve_workspace_path_fn=resolve_workspace_path,
        format_workspace_path_fn=format_workspace_path,
        collect_search_files_fn=collect_search_files,
        read_searchable_text_fn=read_searchable_text,
        semantic_code_search_fn=semantic_code_search,
        inspect_code_symbol_fn=inspect_code_symbol,
        inspect_iguana_fn=inspect_iguana,
        preview_file_edit_fn=preview_file_edit,
        preview_cmd_command_fn=preview_cmd_command,
        apply_pending_file_edit_fn=apply_pending_file_edit,
        discard_pending_file_edit_fn=discard_pending_file_edit,
        preview_directory_create_fn=preview_directory_create,
        fetch_public_web_content_fn=fetch_public_web_content,
        strip_html_to_text_fn=strip_html_to_text,
        browse_webpage_fn=browse_webpage,
        format_search_entries_fn=format_search_entries,
        search_public_web_entries_fn=search_public_web_entries,
        parallel_research_fn=parallel_research,
        execute_python_code_fn=execute_python_code,
        search_conversation_memory_fn=search_conversation_memory,
    )


def run_assistant_turn(messages):
    return run_assistant_turn_detailed(messages)["response_text"]


def main():
    assistant_mode = get_terminal_assistant_mode()
    messages = [{"role": "system", "content": build_system_prompt(assistant_mode=assistant_mode)}]

    enable_ansi_colors()
    print(build_terminal_ready_message(assistant_mode))

    while True:
        user_message = prompt_user_message()

        if not user_message:
            continue

        if user_message.lower() in EXIT_COMMANDS:
            print("Goodbye.")
            break

        normalized_message = normalize_user_message(user_message)
        if not normalized_message:
            continue

        messages.append({"role": "user", "content": normalized_message})
        turn_result = run_assistant_turn_detailed(messages, tool_event_callback=show_terminal_tool_event)
        assistant_message = turn_result["response_text"]
        display_assistant_response(assistant_message)
        messages.append({"role": "assistant", "content": assistant_message})


if __name__ == "__main__":
    main()