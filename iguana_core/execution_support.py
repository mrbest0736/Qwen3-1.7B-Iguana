import json


def append_tool_exchange(messages, planned_tool_call, tool_result=None, tool_error=None):
    tool_name = planned_tool_call["tool_name"]
    assistant_tool_message = json.dumps(planned_tool_call, ensure_ascii=True)
    updated_messages = [*messages, {"role": "assistant", "content": assistant_tool_message}]

    if tool_error is not None:
        updated_messages.append({"role": "system", "content": f"TOOL_ERROR for {tool_name}: {tool_error}"})
    else:
        updated_messages.append({"role": "system", "content": f"TOOL_RESULT for {tool_name}: {tool_result}"})

    return updated_messages


def normalize_final_response(response_text, extract_direct_answer_fn, build_response_payload_fn):
    direct_answer = extract_direct_answer_fn(response_text)
    if direct_answer is not None and direct_answer != build_response_payload_fn(response_text)["response"]:
        return direct_answer
    return response_text


def emit_tool_event(tool_event_callback, event_payload):
    if tool_event_callback is None:
        return

    try:
        tool_event_callback(event_payload)
    except Exception:
        return