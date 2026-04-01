import json


def should_use_workflow_planner(user_message):
    lowered = user_message.lower().strip()
    workflow_markers = [
        "step by step",
        "workflow",
        "analyze",
        "investigate",
        "debug",
        "review",
        "audit",
        "compare",
        "refactor",
        "trace",
        "walk through",
        "fix",
        "improve",
    ]
    sequencing_markers = [" and then ", " then ", " first ", " after ", " before ", " finally "]
    marker_hits = sum(1 for marker in workflow_markers if marker in lowered)
    sequencing_hits = sum(1 for marker in sequencing_markers if marker in f" {lowered} ")
    return marker_hits >= 2 or (marker_hits >= 1 and sequencing_hits >= 1)


def normalize_workflow_plan(raw_plan, *, max_workflow_milestones, tool_definitions):
    if not isinstance(raw_plan, dict):
        return []

    raw_milestones = raw_plan.get("milestones", [])
    if not isinstance(raw_milestones, list):
        return []

    normalized_milestones = []
    for milestone in raw_milestones[:max_workflow_milestones]:
        if not isinstance(milestone, dict):
            continue

        title = str(milestone.get("title") or milestone.get("step") or milestone.get("label") or "").strip()
        goal = str(milestone.get("goal") or milestone.get("description") or title).strip()
        raw_preferred_tools = milestone.get("preferred_tools", [])
        if not title or not goal:
            continue

        preferred_tools = []
        if isinstance(raw_preferred_tools, list):
            for tool_name in raw_preferred_tools:
                if isinstance(tool_name, str) and tool_name.strip() in tool_definitions:
                    preferred_tools.append(tool_name.strip())

        normalized_milestones.append(
            {
                "title": title[:60],
                "goal": goal[:180],
                "preferred_tools": preferred_tools[:3],
            }
        )

    return normalized_milestones


def build_workflow_plan(
    messages,
    user_message,
    extra_system_messages=None,
    execution_context=None,
    *,
    build_retrieval_context_message_fn,
    tool_definitions,
    max_workflow_milestones,
    max_workflow_plan_tokens,
    generate_response_text_fn,
    parse_json_object_from_text_fn,
    normalize_workflow_plan_fn,
):
    workflow_messages = [message.copy() for message in messages]

    for extra_message in extra_system_messages or []:
        if isinstance(extra_message, str) and extra_message.strip():
            workflow_messages.append({"role": "system", "content": extra_message.strip()})

    retrieval_context = build_retrieval_context_message_fn(messages, user_message, execution_context=execution_context)
    if retrieval_context:
        workflow_messages.append({"role": "system", "content": retrieval_context})

    available_tools = ", ".join(sorted(tool_definitions))
    workflow_messages.append(
        {
            "role": "system",
            "content": (
                "Create a compact workflow plan for the user request before tool use begins. "
                "Do not call tools. Respond with ONLY valid JSON using this schema: "
                '{"milestones": [{"title": "short milestone", "goal": "what to achieve", "preferred_tools": ["tool_name"]}]}. '
                f"Use 2 to {max_workflow_milestones} milestones when the task is truly multi-step, otherwise return {{\"milestones\": []}}. "
                "Keep titles short, keep goals concrete, and only list preferred tools from this set: "
                f"{available_tools}."
            ),
        }
    )

    workflow_response = generate_response_text_fn(
        workflow_messages,
        max_new_tokens=max_workflow_plan_tokens,
        temperature=0.2,
        top_p=0.8,
    )
    return normalize_workflow_plan_fn(parse_json_object_from_text_fn(workflow_response))


def format_workflow_plan_context(workflow_plan, completed_workflow_steps):
    if not workflow_plan:
        return ""

    context_lines = ["Workflow plan:"]
    for index, milestone in enumerate(workflow_plan, start=1):
        if index <= completed_workflow_steps:
            milestone_status = "done"
        elif index == completed_workflow_steps + 1:
            milestone_status = "active"
        else:
            milestone_status = "pending"

        line = f"{index}. [{milestone_status}] {milestone['title']}: {milestone['goal']}"
        preferred_tools = milestone.get("preferred_tools") or []
        if preferred_tools:
            line += " | preferred tools: " + ", ".join(preferred_tools)
        context_lines.append(line)

    return "\n".join(context_lines)


def get_active_workflow_milestone(workflow_plan, completed_workflow_steps):
    if not workflow_plan:
        return None
    if completed_workflow_steps < 0 or completed_workflow_steps >= len(workflow_plan):
        return None
    return workflow_plan[completed_workflow_steps]


def advance_workflow_progress(tool_traces, workflow_plan, completed_workflow_steps, *, get_active_workflow_milestone_fn):
    active_milestone = get_active_workflow_milestone_fn(workflow_plan, completed_workflow_steps)
    if active_milestone is None:
        return completed_workflow_steps

    successful_tools = {
        tool_trace["tool_name"]
        for tool_trace in tool_traces
        if tool_trace.get("status") == "ok" and isinstance(tool_trace.get("tool_name"), str)
    }
    if not successful_tools:
        return completed_workflow_steps

    preferred_tools = set(active_milestone.get("preferred_tools") or [])
    if preferred_tools and successful_tools.isdisjoint(preferred_tools):
        return completed_workflow_steps

    return min(completed_workflow_steps + 1, len(workflow_plan))


def collect_tool_router_candidates(
    user_message,
    execution_context=None,
    *,
    detect_pending_file_edit_tool_call_fn,
    extract_math_expression_fn,
    detector_specs,
):
    candidates = []

    pending_edit_tool_call = detect_pending_file_edit_tool_call_fn(user_message, execution_context=execution_context)
    if pending_edit_tool_call:
        candidates.append({"tool_call": pending_edit_tool_call, "score": 100, "reason": "pending approval action"})

    math_expression = extract_math_expression_fn(user_message)
    if math_expression:
        candidates.append(
            {
                "tool_call": {"tool_name": "calculate", "arguments": {"expression": math_expression}},
                "score": 97,
                "reason": "math expression detected",
            }
        )

    for detector_fn, score, reason in detector_specs:
        tool_call = detector_fn(user_message)
        if tool_call:
            candidates.append({"tool_call": tool_call, "score": score, "reason": reason})

    return candidates


def score_tool_router_candidate(
    candidate,
    user_message,
    active_milestone=None,
    *,
    normalize_code_search_text_fn,
):
    score = candidate["score"]
    tool_name = candidate["tool_call"]["tool_name"]
    normalized_message = normalize_code_search_text_fn(user_message)

    if active_milestone:
        preferred_tools = set(active_milestone.get("preferred_tools") or [])
        if tool_name in preferred_tools:
            score += 14

        milestone_goal = normalize_code_search_text_fn(active_milestone.get("goal", ""))
        if milestone_goal and any(term in normalized_message for term in milestone_goal.split() if len(term) >= 4):
            score += 2

    if tool_name == "inspect_code_symbol" and any(marker in normalized_message for marker in ["calls", "callers", "callees", "references"]):
        score += 4
    if tool_name == "search_conversation_memory" and any(marker in normalized_message for marker in ["memory", "remember", "previous", "prior"]):
        score += 4
    if tool_name == "semantic_code_search" and any(marker in normalized_message for marker in ["where", "handles", "implementation", "logic"]):
        score += 4

    return score


def plan_tool_call(
    user_message,
    execution_context=None,
    workflow_plan=None,
    completed_workflow_steps=0,
    *,
    collect_tool_router_candidates_fn,
    get_active_workflow_milestone_fn,
    score_tool_router_candidate_fn,
):
    candidates = collect_tool_router_candidates_fn(user_message, execution_context=execution_context)
    if not candidates:
        return None

    active_milestone = get_active_workflow_milestone_fn(workflow_plan or [], completed_workflow_steps)
    ranked_candidates = sorted(
        candidates,
        key=lambda candidate: (
            -score_tool_router_candidate_fn(candidate, user_message, active_milestone=active_milestone),
            candidate["tool_call"]["tool_name"],
        ),
    )
    return ranked_candidates[0]["tool_call"]


def build_tool_answer(tool_name, tool_result):
    if tool_name == "calculate":
        return tool_result.replace("Calculation result:", "The result is", 1)

    if tool_name in {"get_current_time", "ascii_artwork"}:
        return tool_result

    return tool_result


def build_tool_followup_messages(messages, tool_name, tool_result):
    return [
        *messages,
        {"role": "system", "content": f"TOOL_RESULT for {tool_name}: {tool_result}"},
        {
            "role": "system",
            "content": (
                "Answer the user directly using the tool result above. "
                "Do not call another tool. Do not output JSON. Markdown and fenced code blocks are allowed."
            ),
        },
    ]


def answer_from_tool_result(
    messages,
    tool_name,
    tool_result,
    *,
    generate_response_text_fn,
    parse_tool_call_fn,
    is_unhelpful_response_fn,
    build_tool_answer_fn,
    build_tool_followup_messages_fn,
):
    if tool_name in {"calculate", "get_current_time", "ascii_artwork"}:
        return build_tool_answer_fn(tool_name, tool_result)

    response_text = generate_response_text_fn(build_tool_followup_messages_fn(messages, tool_name, tool_result))
    if not response_text or parse_tool_call_fn(response_text) or is_unhelpful_response_fn(response_text):
        return build_tool_answer_fn(tool_name, tool_result)

    return response_text


def build_tool_call_signature(tool_call):
    return json.dumps(
        {
            "tool_name": tool_call["tool_name"],
            "arguments": tool_call.get("arguments", {}),
        },
        ensure_ascii=True,
        sort_keys=True,
    )


def normalize_parallel_tool_calls(
    tool_calls,
    *,
    max_parallel_tool_calls,
    tool_definitions,
    parallel_tool_allowlist,
    build_tool_call_signature_fn,
):
    if not isinstance(tool_calls, list):
        raise ValueError("The tool_calls argument must be a list of tool calls.")

    normalized_calls = []
    seen_signatures = set()
    for raw_call in tool_calls[:max_parallel_tool_calls]:
        if not isinstance(raw_call, dict):
            raise ValueError("Each parallel tool call must be an object.")

        tool_name = raw_call.get("tool_name") or raw_call.get("tool")
        arguments = raw_call.get("arguments", {})
        if not isinstance(tool_name, str) or not isinstance(arguments, dict):
            raise ValueError("Each parallel tool call must include tool_name and arguments.")

        normalized_tool_name = tool_name.strip()
        if normalized_tool_name == "parallel_tool_batch":
            raise ValueError("Nested parallel_tool_batch calls are not allowed.")
        if normalized_tool_name not in tool_definitions:
            raise ValueError(f"Unknown tool in parallel batch: {normalized_tool_name}")
        if normalized_tool_name not in parallel_tool_allowlist:
            raise ValueError(f"Tool not allowed in parallel batch: {normalized_tool_name}")

        normalized_call = {"tool_name": normalized_tool_name, "arguments": arguments}
        call_signature = build_tool_call_signature_fn(normalized_call)
        if call_signature in seen_signatures:
            continue

        seen_signatures.add(call_signature)
        normalized_calls.append(normalized_call)

    if len(normalized_calls) < 2:
        raise ValueError("parallel_tool_batch requires at least two distinct allowed tool calls.")

    return normalized_calls


def filter_seen_tool_call(planned_tool_call, seen_tool_calls, *, build_tool_call_signature_fn):
    if planned_tool_call["tool_name"] != "parallel_tool_batch":
        call_signature = build_tool_call_signature_fn(planned_tool_call)
        if call_signature in seen_tool_calls:
            return None

        seen_tool_calls.add(call_signature)
        return planned_tool_call

    filtered_calls = []
    for tool_call in planned_tool_call["arguments"].get("tool_calls", []):
        call_signature = build_tool_call_signature_fn(tool_call)
        if call_signature in seen_tool_calls:
            continue

        seen_tool_calls.add(call_signature)
        filtered_calls.append(tool_call)

    if not filtered_calls:
        return None
    if len(filtered_calls) == 1:
        return filtered_calls[0]

    return {"tool_name": "parallel_tool_batch", "arguments": {"tool_calls": filtered_calls}}


def append_tool_exchanges(messages, planned_tool_call, tool_traces):
    assistant_tool_message = json.dumps(planned_tool_call, ensure_ascii=True)
    updated_messages = [*messages, {"role": "assistant", "content": assistant_tool_message}]

    for tool_trace in tool_traces:
        if tool_trace["status"] == "error":
            updated_messages.append(
                {"role": "system", "content": f"TOOL_ERROR for {tool_trace['tool_name']}: {tool_trace['result']}"}
            )
        else:
            updated_messages.append(
                {"role": "system", "content": f"TOOL_RESULT for {tool_trace['tool_name']}: {tool_trace['result']}"}
            )

    return updated_messages


def build_tool_trace_followup_messages(messages, planned_tool_call, tool_traces, *, append_tool_exchanges_fn):
    return [
        *append_tool_exchanges_fn(messages, planned_tool_call, tool_traces),
        {
            "role": "system",
            "content": (
                "Answer the user directly using the tool result(s) above. "
                "Do not call another tool. Do not output JSON. Markdown and fenced code blocks are allowed."
            ),
        },
    ]


def format_parallel_tool_result(tool_traces):
    result_lines = [f"Parallel tools executed: {len(tool_traces)}"]
    for index, tool_trace in enumerate(tool_traces, start=1):
        result_lines.append(f"{index}. {tool_trace['tool_name']} [{tool_trace['status']}]")
        result_lines.append(str(tool_trace["result"]))
    return "\n\n".join(result_lines)


def answer_from_tool_traces(
    messages,
    planned_tool_call,
    tool_traces,
    *,
    answer_from_tool_result_fn,
    generate_response_text_fn,
    build_tool_trace_followup_messages_fn,
    parse_tool_call_fn,
    is_unhelpful_response_fn,
    format_parallel_tool_result_fn,
):
    if len(tool_traces) == 1 and tool_traces[0]["status"] == "ok":
        return answer_from_tool_result_fn(messages, tool_traces[0]["tool_name"], tool_traces[0]["result"])

    response_text = generate_response_text_fn(build_tool_trace_followup_messages_fn(messages, planned_tool_call, tool_traces))
    if not response_text or parse_tool_call_fn(response_text) or is_unhelpful_response_fn(response_text):
        if len(tool_traces) == 1:
            return str(tool_traces[0]["result"])
        return format_parallel_tool_result_fn(tool_traces)

    return response_text


def get_primary_tool_used(tool_trace):
    if not tool_trace:
        return None

    if any(trace.get("batch_id") for trace in tool_trace):
        return "parallel_tool_batch"

    return tool_trace[-1]["tool_name"]


def build_augmented_messages(
    messages,
    user_message,
    extra_system_messages=None,
    remaining_steps=0,
    force_direct_answer=False,
    workflow_plan=None,
    completed_workflow_steps=0,
    execution_context=None,
    *,
    max_tool_steps,
    get_active_workflow_milestone_fn,
    build_retrieval_context_message_fn,
    format_workflow_plan_context_fn,
):
    augmented_messages = [message.copy() for message in messages]
    active_milestone = get_active_workflow_milestone_fn(workflow_plan or [], completed_workflow_steps)
    has_tool_results = any(
        message.get("role") == "system"
        and str(message.get("content") or "").startswith(("TOOL_RESULT", "TOOL_ERROR"))
        for message in messages
    )

    for extra_message in extra_system_messages or []:
        if isinstance(extra_message, str) and extra_message.strip():
            augmented_messages.append({"role": "system", "content": extra_message.strip()})

    retrieval_context = build_retrieval_context_message_fn(messages, user_message, execution_context=execution_context)
    if retrieval_context:
        augmented_messages.append({"role": "system", "content": retrieval_context})

    workflow_context = format_workflow_plan_context_fn(workflow_plan or [], completed_workflow_steps)
    if workflow_context:
        augmented_messages.append(
            {
                "role": "system",
                "content": workflow_context + "\nPrefer finishing the active milestone before skipping ahead.",
            }
        )
    if active_milestone:
        active_tool_text = ", ".join(active_milestone.get("preferred_tools") or []) or "none listed"
        augmented_messages.append(
            {
                "role": "system",
                "content": (
                    f"Active workflow milestone: {active_milestone['title']}. "
                    f"Goal: {active_milestone['goal']}. Preferred tools: {active_tool_text}."
                ),
            }
        )

    if force_direct_answer:
        augmented_messages.append(
            {
                "role": "system",
                "content": (
                    "Answer the user directly now using the available context. Do not call another tool or output JSON."
                ),
            }
        )
        if has_tool_results:
            augmented_messages.append(
                {
                    "role": "system",
                    "content": (
                        "Use the TOOL_RESULT and TOOL_ERROR messages already present above as real tool output. "
                        "If a successful TOOL_RESULT contains the requested facts, answer from it directly. "
                        "Do not claim that you cannot access, browse, search, check, or provide that information when the tool already returned it."
                    ),
                }
            )
    else:
        augmented_messages.append(
            {
                "role": "system",
                "content": (
                    f"You may use up to {remaining_steps} more tool step(s) if needed. "
                    "Prefer answering directly once you already have enough information. "
                    "If a prior TOOL_RESULT already answers the user, respond from it instead of denying access. "
                    "If you are unsure about a factual claim, date, statistic, or current event, use mid_search before answering instead of guessing. "
                    "Do not say that you should or recommend using a tool; call it directly when needed. "
                    "If the user asks where code lives or what part of the workspace handles something, use semantic_code_search before guessing. "
                    "If two or three independent read-only tool lookups would help, you may use parallel_tool_batch to run them together. "
                    "Do not repeat the same tool call with identical arguments."
                ),
            }
        )

    return augmented_messages