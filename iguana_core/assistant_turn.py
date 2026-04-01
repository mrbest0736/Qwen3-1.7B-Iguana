def run_assistant_turn_detailed(
    messages,
    extra_system_messages=None,
    tool_event_callback=None,
    turn_context=None,
    *,
    max_tool_steps,
    max_workflow_tool_steps,
    detect_malicious_request_category_fn,
    is_system_prompt_question_fn,
    build_system_prompt_refusal_fn,
    is_app_version_question_fn,
    build_app_version_response_fn,
    build_malicious_request_refusal_fn,
    is_coding_request_fn,
    generate_coding_response_fn,
    build_augmented_messages_fn,
    should_use_workflow_planner_fn,
    build_workflow_plan_fn,
    plan_tool_call_fn,
    generate_response_text_fn,
    parse_tool_call_fn,
    infer_tool_call_from_response_text_fn,
    normalize_final_response_fn,
    get_primary_tool_used_fn,
    filter_seen_tool_call_fn,
    show_tool_status_fn,
    execute_planned_tool_call_fn,
    answer_from_tool_result_fn,
    advance_workflow_progress_fn,
    append_tool_exchanges_fn,
    emit_tool_event_fn,
    poll_background_task_updates_fn,
):
    user_message = messages[-1]["content"]
    malicious_category = detect_malicious_request_category_fn(user_message)

    if is_system_prompt_question_fn(user_message):
        return {
            "response_text": build_system_prompt_refusal_fn(),
            "tool_used": None,
            "tool_trace": [],
        }

    if is_app_version_question_fn(user_message):
        return {
            "response_text": build_app_version_response_fn(),
            "tool_used": None,
            "tool_trace": [],
        }

    if malicious_category:
        return {
            "response_text": build_malicious_request_refusal_fn(malicious_category),
            "tool_used": None,
            "tool_trace": [],
        }

    if is_coding_request_fn(user_message):
        coding_response = generate_coding_response_fn(
            build_augmented_messages_fn(
                messages,
                user_message,
                extra_system_messages,
                remaining_steps=0,
                force_direct_answer=True,
                execution_context=turn_context,
            ),
            user_message,
        )
        return {
            "response_text": coding_response,
            "tool_used": None,
            "tool_trace": [],
        }

    working_messages = [message.copy() for message in messages]
    seen_tool_calls = set()
    tool_trace = []
    workflow_plan = (
        build_workflow_plan_fn(messages, user_message, extra_system_messages, execution_context=turn_context)
        if should_use_workflow_planner_fn(user_message)
        else []
    )
    completed_workflow_steps = 0
    background_task_snapshot = {}
    tool_step_limit = max_tool_steps
    if workflow_plan:
        tool_step_limit = max(max_tool_steps, min(max_workflow_tool_steps, len(workflow_plan) + 1))
    heuristic_tool_call = plan_tool_call_fn(
        user_message,
        execution_context=turn_context,
        workflow_plan=workflow_plan,
        completed_workflow_steps=completed_workflow_steps,
    )

    def poll_background_task_updates():
        nonlocal background_task_snapshot
        if poll_background_task_updates_fn is None:
            return

        try:
            update_payload = poll_background_task_updates_fn(background_task_snapshot)
        except Exception:
            return

        if not isinstance(update_payload, dict):
            return

        background_task_snapshot = update_payload.get("snapshot", background_task_snapshot)
        for event_payload in update_payload.get("updates", []):
            emit_tool_event_fn(tool_event_callback, event_payload)

    poll_background_task_updates()

    for step_index in range(tool_step_limit):
        remaining_steps = tool_step_limit - step_index
        poll_background_task_updates()

        if step_index == 0 and heuristic_tool_call:
            planned_tool_call = heuristic_tool_call
        else:
            planning_messages = build_augmented_messages_fn(
                working_messages,
                user_message,
                extra_system_messages,
                remaining_steps=remaining_steps,
                workflow_plan=workflow_plan,
                completed_workflow_steps=completed_workflow_steps,
                execution_context=turn_context,
            )
            response_text = generate_response_text_fn(planning_messages)
            poll_background_task_updates()
            planned_tool_call = parse_tool_call_fn(response_text)
            if not planned_tool_call:
                planned_tool_call = infer_tool_call_from_response_text_fn(response_text, user_message)

            if not planned_tool_call:
                return {
                    "response_text": normalize_final_response_fn(response_text),
                    "tool_used": get_primary_tool_used_fn(tool_trace),
                    "tool_trace": tool_trace,
                }

        planned_tool_call = filter_seen_tool_call_fn(planned_tool_call, seen_tool_calls)
        if not planned_tool_call:
            break

        show_tool_status_fn(planned_tool_call["tool_name"], planned_tool_call["arguments"])
        current_tool_traces = execute_planned_tool_call_fn(
            planned_tool_call,
            batch_id=f"parallel-step-{step_index + 1}",
            tool_event_callback=tool_event_callback,
            execution_context={"messages": working_messages, "user_message": user_message, **(turn_context or {})},
        )
        poll_background_task_updates()
        tool_trace.extend(current_tool_traces)
        completed_workflow_steps = advance_workflow_progress_fn(
            current_tool_traces,
            workflow_plan,
            completed_workflow_steps,
        )
        working_messages = append_tool_exchanges_fn(working_messages, planned_tool_call, current_tool_traces)

    if len(tool_trace) == 1 and tool_trace[0].get("status") == "ok":
        return {
            "response_text": answer_from_tool_result_fn(messages, tool_trace[0]["tool_name"], tool_trace[0]["result"]),
            "tool_used": get_primary_tool_used_fn(tool_trace),
            "tool_trace": tool_trace,
        }

    forced_response = generate_response_text_fn(
        build_augmented_messages_fn(
            working_messages,
            user_message,
            extra_system_messages,
            remaining_steps=0,
            force_direct_answer=True,
            workflow_plan=workflow_plan,
            completed_workflow_steps=completed_workflow_steps,
            execution_context=turn_context,
        )
    )
    poll_background_task_updates()
    return {
        "response_text": normalize_final_response_fn(forced_response),
        "tool_used": get_primary_tool_used_fn(tool_trace),
        "tool_trace": tool_trace,
    }