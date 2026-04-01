import time
from concurrent.futures import ThreadPoolExecutor, as_completed


def execute_single_tool_trace(
    tool_name,
    arguments,
    batch_id=None,
    batch_index=None,
    batch_size=None,
    tool_event_callback=None,
    execution_context=None,
    *,
    emit_tool_event_fn,
    execute_tool_fn,
    summarize_tool_activity_fn,
):
    emit_tool_event_fn(
        tool_event_callback,
        {
            "tool_name": tool_name,
            "arguments": arguments,
            "status": "running",
            "batch_id": batch_id,
            "batch_index": batch_index,
            "batch_size": batch_size,
        },
    )

    try:
        tool_result = execute_tool_fn(tool_name, arguments, execution_context=execution_context)
        activity_text = summarize_tool_activity_fn(tool_name, arguments, tool_result)
        tool_trace = {
            "tool_name": tool_name,
            "arguments": arguments,
            "status": "ok",
            "result": tool_result,
            "activity": activity_text,
            "batch_id": batch_id,
            "batch_index": batch_index,
            "batch_size": batch_size,
        }
        emit_tool_event_fn(tool_event_callback, tool_trace)
        return tool_trace
    except Exception as error:
        activity_text = summarize_tool_activity_fn(tool_name, arguments, str(error))
        tool_trace = {
            "tool_name": tool_name,
            "arguments": arguments,
            "status": "error",
            "result": str(error),
            "activity": activity_text or f"{tool_name} failed: {error}",
            "batch_id": batch_id,
            "batch_index": batch_index,
            "batch_size": batch_size,
        }
        emit_tool_event_fn(tool_event_callback, tool_trace)
        return tool_trace


def execute_parallel_tool_batch(
    tool_calls,
    batch_id,
    tool_event_callback=None,
    execution_context=None,
    *,
    normalize_parallel_tool_calls_fn,
    execute_single_tool_trace_fn,
    max_parallel_tool_calls,
):
    normalized_calls = normalize_parallel_tool_calls_fn(tool_calls)
    tool_traces = []
    with ThreadPoolExecutor(max_workers=min(len(normalized_calls), max_parallel_tool_calls)) as executor:
        future_map = {
            executor.submit(
                execute_single_tool_trace_fn,
                tool_call["tool_name"],
                tool_call["arguments"],
                batch_id,
                index,
                len(normalized_calls),
                tool_event_callback,
                execution_context,
            ): index
            for index, tool_call in enumerate(normalized_calls)
        }

        for future in as_completed(future_map):
            tool_traces.append(future.result())

    tool_traces.sort(key=lambda trace: trace.get("batch_index", 0))
    return tool_traces


def execute_planned_tool_call(
    planned_tool_call,
    batch_id=None,
    tool_event_callback=None,
    execution_context=None,
    *,
    execute_parallel_tool_batch_fn,
    execute_single_tool_trace_fn,
):
    if planned_tool_call["tool_name"] == "parallel_tool_batch":
        current_batch_id = batch_id or f"parallel-{int(time.time() * 1000)}"
        return execute_parallel_tool_batch_fn(
            planned_tool_call["arguments"].get("tool_calls", []),
            current_batch_id,
            tool_event_callback=tool_event_callback,
            execution_context=execution_context,
        )

    return [
        execute_single_tool_trace_fn(
            planned_tool_call["tool_name"],
            planned_tool_call["arguments"],
            tool_event_callback=tool_event_callback,
            execution_context=execution_context,
        )
    ]