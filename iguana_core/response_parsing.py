import re


THINKING_BLOCK_PATTERN = re.compile(r"(?is)<think>\s*(.*?)\s*</think>")


def split_thinking_content(response_text):
    candidate = response_text.strip()
    if not candidate:
        return "", ""

    thinking_match = THINKING_BLOCK_PATTERN.search(candidate)
    if not thinking_match:
        sanitized_response = re.sub(r"(?is)</?think>", "", candidate).strip()
        return "", sanitized_response

    thinking_text = thinking_match.group(1).strip()
    final_response = THINKING_BLOCK_PATTERN.sub("", candidate, count=1).strip()
    final_response = re.sub(r"(?is)</?think>", "", final_response).strip()
    return thinking_text, final_response


def build_response_payload(response_text):
    thinking_text, final_response = split_thinking_content(response_text)
    return {
        "thinking": thinking_text,
        "response": final_response,
        "raw_response": response_text.strip(),
    }


__all__ = ["split_thinking_content", "build_response_payload"]