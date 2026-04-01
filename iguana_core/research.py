import html
import importlib.util
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, urlopen


DEFAULT_USER_AGENT = "Qwen3-Local-Agent/1.0"


def format_search_entries(entries, max_search_results):
    formatted_results = []
    for index, entry in enumerate(entries[:max_search_results], start=1):
        title_text = (entry.get("title") or "Result").strip()
        snippet_text = (entry.get("snippet") or "").strip()
        url_text = (entry.get("url") or "").strip()

        line = f"{index}. {title_text}"
        if snippet_text:
            line += f": {snippet_text}"
        if url_text:
            line += f" ({url_text})"
        formatted_results.append(line)

    return formatted_results


def merge_search_entries(*entry_lists, max_search_results):
    merged_entries = []
    seen_keys = set()

    for entry_list in entry_lists:
        for entry in entry_list:
            url_text = (entry.get("url") or "").strip()
            title_text = (entry.get("title") or "").strip().lower()
            dedupe_key = url_text or title_text
            if not dedupe_key or dedupe_key in seen_keys:
                continue

            seen_keys.add(dedupe_key)
            merged_entries.append(entry)
            if len(merged_entries) >= max_search_results:
                return merged_entries

    return merged_entries


def search_duckduckgo_instant_entries(query, *, max_search_results, user_agent=DEFAULT_USER_AGENT):
    request_url = "https://api.duckduckgo.com/?" + urlencode(
        {
            "q": query,
            "format": "json",
            "no_html": 1,
            "no_redirect": 1,
            "skip_disambig": 0,
        }
    )
    request = Request(request_url, headers={"User-Agent": user_agent})

    with urlopen(request, timeout=10) as response:
        search_data = json.loads(response.read().decode("utf-8", errors="replace"))

    entries = []
    abstract_text = search_data.get("AbstractText", "").strip()
    abstract_url = search_data.get("AbstractURL", "").strip()
    answer_text = search_data.get("Answer", "").strip()

    if abstract_text:
        heading = search_data.get("Heading", "Top result").strip() or "Top result"
        entries.append({"title": heading, "snippet": abstract_text, "url": abstract_url})
    elif answer_text:
        entries.append({"title": "Direct answer", "snippet": answer_text, "url": abstract_url})

    def collect_related_topics(items):
        for item in items:
            if len(entries) >= max_search_results:
                return
            if isinstance(item, dict) and "Topics" in item:
                collect_related_topics(item["Topics"])
                continue
            text = item.get("Text", "").strip() if isinstance(item, dict) else ""
            first_url = item.get("FirstURL", "").strip() if isinstance(item, dict) else ""
            if not text:
                continue
            if " - " in text:
                title_text, snippet_text = text.split(" - ", 1)
            else:
                title_text, snippet_text = text, ""
            entries.append(
                {
                    "title": title_text.strip() or "Result",
                    "snippet": snippet_text.strip(),
                    "url": first_url,
                }
            )

    collect_related_topics(search_data.get("RelatedTopics", []))
    return entries[:max_search_results]


def search_duckduckgo_instant(query, *, max_search_results):
    return format_search_entries(
        search_duckduckgo_instant_entries(query, max_search_results=max_search_results),
        max_search_results,
    )


def search_duckduckgo_html_entries(
    query,
    *,
    max_search_results,
    max_fetch_bytes,
    strip_html_to_text_fn,
    user_agent=DEFAULT_USER_AGENT,
):
    request_url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    request = Request(request_url, headers={"User-Agent": user_agent})

    with urlopen(request, timeout=10) as response:
        page_text = response.read(max_fetch_bytes).decode("utf-8", errors="replace")

    matches = re.findall(
        r'(?is)<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)',
        page_text,
    )

    entries = []
    for url, title_html, block_html in matches:
        title_text = strip_html_to_text_fn(title_html)
        snippet_match = re.search(
            r'(?is)<a[^>]+class="result__snippet"[^>]*>(.*?)</a>|<div[^>]+class="result__snippet"[^>]*>(.*?)</div>',
            block_html,
        )
        snippet_html = ""
        if snippet_match:
            snippet_html = snippet_match.group(1) or snippet_match.group(2) or ""
        snippet_text = strip_html_to_text_fn(snippet_html) if snippet_html else ""

        if not title_text:
            continue

        entries.append(
            {
                "title": title_text,
                "snippet": snippet_text,
                "url": html.unescape(url),
            }
        )

        if len(entries) >= max_search_results:
            break

    return entries


def search_duckduckgo_html(query, *, max_search_results, max_fetch_bytes, strip_html_to_text_fn):
    return format_search_entries(
        search_duckduckgo_html_entries(
            query,
            max_search_results=max_search_results,
            max_fetch_bytes=max_fetch_bytes,
            strip_html_to_text_fn=strip_html_to_text_fn,
        ),
        max_search_results,
    )


def search_public_web_entries(query, *, max_search_results, max_fetch_bytes, strip_html_to_text_fn):
    collected_entries = []
    encountered_error = None

    providers = (
        lambda value: search_duckduckgo_html_entries(
            value,
            max_search_results=max_search_results,
            max_fetch_bytes=max_fetch_bytes,
            strip_html_to_text_fn=strip_html_to_text_fn,
        ),
        lambda value: search_duckduckgo_instant_entries(value, max_search_results=max_search_results),
    )

    for provider in providers:
        try:
            provider_entries = provider(query)
        except (HTTPError, URLError) as error:
            encountered_error = error
            continue

        collected_entries = merge_search_entries(
            collected_entries,
            provider_entries,
            max_search_results=max_search_results,
        )
        if len(collected_entries) >= max_search_results:
            break

    if collected_entries:
        return collected_entries[:max_search_results]

    if encountered_error is not None:
        raise encountered_error

    return []


def build_research_query_terms(query, research_stopwords):
    return [
        token
        for token in re.findall(r"[a-z0-9]+", query.lower())
        if len(token) > 2 and token not in research_stopwords
    ]


def split_research_sentences(text):
    compact_text = re.sub(r"\s+", " ", text).strip()
    if not compact_text:
        return []
    return [
        sentence.strip()
        for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9\"])', compact_text)
        if sentence.strip()
    ]


def clip_research_text(text, max_chars):
    compact_text = re.sub(r"\s+", " ", text).strip()
    if len(compact_text) <= max_chars:
        return compact_text
    return compact_text[:max_chars].rstrip() + "..."


def normalize_datetime_value(date_value):
    if date_value.tzinfo is not None:
        return date_value.astimezone(timezone.utc).replace(tzinfo=None)
    return date_value


def parse_date_candidate(date_text):
    if not isinstance(date_text, str) or not date_text.strip():
        return None

    cleaned_text = html.unescape(date_text).strip().strip(".,;()[]")
    cleaned_text = re.sub(r"\s+", " ", cleaned_text)
    if not cleaned_text:
        return None

    iso_candidate = cleaned_text.replace("Z", "+00:00")
    try:
        return normalize_datetime_value(datetime.fromisoformat(iso_candidate))
    except ValueError:
        pass

    try:
        return normalize_datetime_value(parsedate_to_datetime(cleaned_text))
    except (TypeError, ValueError, IndexError, OverflowError):
        pass

    for date_format in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %B %Y",
        "%d %b %Y",
    ):
        try:
            return datetime.strptime(cleaned_text, date_format)
        except ValueError:
            continue

    return None


def classify_source_age_days(age_days):
    if age_days <= 120:
        return "recent"
    if age_days <= 730:
        return "aging"
    return "older"


def extract_date_candidates_from_html(raw_html):
    candidates = []
    meta_pattern = re.compile(
        r'(?is)<meta[^>]+(?:name|property|itemprop)=["\']([^"\']+)["\'][^>]+content=["\']([^"\']+)["\']'
    )
    for meta_name, content_value in meta_pattern.findall(raw_html):
        normalized_name = meta_name.strip().lower()
        if normalized_name in {
            "article:published_time",
            "article:modified_time",
            "og:updated_time",
            "datepublished",
            "datemodified",
            "pubdate",
            "lastmod",
        }:
            candidates.append((normalized_name, content_value.strip()))

    return candidates


def extract_date_candidates_from_text(text):
    candidates = []
    if not isinstance(text, str) or not text.strip():
        return candidates

    for matched_text in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        candidates.append(("visible-date", matched_text))
    for matched_text in re.findall(r"\b\d{4}/\d{2}/\d{2}\b", text):
        candidates.append(("visible-date", matched_text))
    for matched_text in re.findall(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},\s+\d{4}\b",
        text,
    ):
        candidates.append(("visible-date", matched_text))
    for matched_text in re.findall(
        r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b",
        text,
    ):
        candidates.append(("visible-date", matched_text))

    return candidates


def extract_source_freshness_signals(
    search_snippet,
    raw_page_text,
    raw_html,
    fetched_page,
    *,
    max_research_freshness_signals,
):
    candidate_signals = []

    for header_name in ("last_modified", "date"):
        header_value = (fetched_page.get("headers") or {}).get(header_name, "")
        if header_value:
            candidate_signals.append((header_name.replace("_", "-"), header_value))

    if raw_html:
        candidate_signals.extend(extract_date_candidates_from_html(raw_html))

    candidate_signals.extend(extract_date_candidates_from_text(search_snippet))
    candidate_signals.extend(extract_date_candidates_from_text(raw_page_text[:2000]))

    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    freshness_signals = []
    seen_keys = set()
    for label, candidate_text in candidate_signals:
        parsed_date = parse_date_candidate(candidate_text)
        if parsed_date is None or parsed_date > now_utc:
            continue

        signal_key = (label, parsed_date.date().isoformat())
        if signal_key in seen_keys:
            continue
        seen_keys.add(signal_key)

        age_days = max(0, (now_utc - parsed_date).days)
        freshness_signals.append(
            {
                "label": label,
                "date_text": candidate_text.strip(),
                "iso_date": parsed_date.date().isoformat(),
                "age_days": age_days,
                "age_label": classify_source_age_days(age_days),
            }
        )
        if len(freshness_signals) >= max_research_freshness_signals:
            break

    freshness_signals.sort(key=lambda signal: signal["age_days"])
    return freshness_signals


def format_freshness_signals(freshness_signals):
    if not freshness_signals:
        return "No clear publication or update date found."

    return "; ".join(
        f"{signal['label']} {signal['date_text']} ({signal['age_label']}, {signal['age_days']} days old)"
        for signal in freshness_signals
    )


def extract_numeric_markers(text):
    return tuple(sorted(set(re.findall(r"\b\d[\d,]*(?:\.\d+)?%?\b", text))))


def has_negation(text):
    lowered_text = text.lower()
    return any(
        token in lowered_text
        for token in (" no ", " not ", " never ", " without ", " denied ", " denies ", " false ")
    )


def get_research_tokens(text, research_stopwords):
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 2 and token not in research_stopwords
    }


def extract_contradiction_signals(text, contradiction_term_groups):
    normalized_text = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()).strip() + " "
    signals = {}

    for label, (positive_terms, negative_terms) in contradiction_term_groups.items():
        positive_match = next((term for term in positive_terms if f" {term} " in normalized_text), None)
        negative_match = next((term for term in negative_terms if f" {term} " in normalized_text), None)

        if positive_match and not negative_match:
            signals[label] = ("positive", positive_match)
        elif negative_match and not positive_match:
            signals[label] = ("negative", negative_match)

    return signals


def describe_conflict_reason(
    left_text,
    right_text,
    similarity,
    *,
    research_stopwords,
    contradiction_term_groups,
):
    reasons = []
    numeric_left = extract_numeric_markers(left_text)
    numeric_right = extract_numeric_markers(right_text)
    if numeric_left and numeric_right and numeric_left != numeric_right:
        reasons.append("different numeric details")

    if has_negation(f" {left_text} ") != has_negation(f" {right_text} "):
        reasons.append("opposite yes/no framing")

    left_signals = extract_contradiction_signals(left_text, contradiction_term_groups)
    right_signals = extract_contradiction_signals(right_text, contradiction_term_groups)
    opposite_terms = []
    for label in sorted(set(left_signals) & set(right_signals)):
        left_polarity, left_term = left_signals[label]
        right_polarity, right_term = right_signals[label]
        if left_polarity != right_polarity:
            opposite_terms.append(f"{left_term} vs {right_term}")

    if opposite_terms:
        reasons.append("opposite terms: " + ", ".join(opposite_terms[:2]))

    shared_tokens = get_research_tokens(left_text, research_stopwords) & get_research_tokens(
        right_text,
        research_stopwords,
    )
    if not reasons:
        return None

    if similarity >= 0.45 or (opposite_terms and len(shared_tokens) >= 3):
        return "; ".join(reasons)

    return None


def get_sentence_similarity(left_text, right_text, research_stopwords):
    left_tokens = get_research_tokens(left_text, research_stopwords)
    right_tokens = get_research_tokens(right_text, research_stopwords)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap_size = len(left_tokens & right_tokens)
    return overlap_size / max(1, min(len(left_tokens), len(right_tokens)))


def select_research_findings(
    text,
    query_terms,
    *,
    research_stopwords,
    contradiction_term_groups,
    max_research_sentences_per_source,
    max_research_excerpt_chars,
):
    ranked_sentences = []
    seen_sentences = set()

    for sentence in split_research_sentences(text):
        lowered_sentence = sentence.lower()
        score = sum(2 for term in query_terms if term in lowered_sentence)
        if re.search(r"\d", sentence):
            score += 1
        if has_negation(f" {sentence} "):
            score += 1
        if extract_contradiction_signals(sentence, contradiction_term_groups):
            score += 2
        if len(sentence) >= 48:
            score += 1
        if score <= 0:
            continue

        normalized_sentence = lowered_sentence.strip()
        if normalized_sentence in seen_sentences:
            continue
        seen_sentences.add(normalized_sentence)
        ranked_sentences.append((score, sentence.strip()))

    ranked_sentences.sort(key=lambda item: (-item[0], len(item[1])))
    findings = [sentence for _, sentence in ranked_sentences[:max_research_sentences_per_source]]
    if findings:
        return findings

    fallback_excerpt = clip_research_text(text, max_research_excerpt_chars)
    return [fallback_excerpt] if fallback_excerpt else []


def select_diverse_search_entries(entries, max_sources):
    selected_entries = []
    fallback_entries = []
    seen_urls = set()
    seen_domains = set()

    for entry in entries:
        url_text = (entry.get("url") or "").strip()
        if not url_text or url_text in seen_urls:
            continue
        seen_urls.add(url_text)

        domain_text = urlparse(url_text).netloc.lower()
        if domain_text and domain_text not in seen_domains:
            seen_domains.add(domain_text)
            selected_entries.append(entry)
        else:
            fallback_entries.append(entry)

        if len(selected_entries) >= max_sources:
            return selected_entries[:max_sources]

    for entry in fallback_entries:
        if len(selected_entries) >= max_sources:
            break
        selected_entries.append(entry)

    return selected_entries[:max_sources]


def fetch_research_source(
    entry,
    query_terms,
    *,
    max_fetch_bytes,
    research_stopwords,
    contradiction_term_groups,
    max_research_freshness_signals,
    max_research_excerpt_chars,
    max_research_sentences_per_source,
    strip_html_to_text_fn,
):
    fetched_page = fetch_public_web_content(entry.get("url"), max_fetch_bytes=max_fetch_bytes)
    raw_page_text = fetched_page["raw_text"]
    page_text = raw_page_text
    source_title = (entry.get("title") or "").strip()
    if fetched_page["content_type"] == "text/html":
        html_title = extract_html_title(raw_page_text, strip_html_to_text_fn)
        if html_title:
            source_title = html_title
        page_text = strip_html_to_text_fn(raw_page_text)

    page_excerpt = clip_research_text(page_text, max_research_excerpt_chars)
    findings = select_research_findings(
        page_text,
        query_terms,
        research_stopwords=research_stopwords,
        contradiction_term_groups=contradiction_term_groups,
        max_research_sentences_per_source=max_research_sentences_per_source,
        max_research_excerpt_chars=max_research_excerpt_chars,
    )
    resolved_url = fetched_page["url"]
    domain_text = urlparse(resolved_url).netloc.lower() or urlparse(entry.get("url") or "").netloc.lower()
    freshness_signals = extract_source_freshness_signals(
        (entry.get("snippet") or "").strip(),
        page_text,
        raw_page_text if fetched_page["content_type"] == "text/html" else "",
        fetched_page,
        max_research_freshness_signals=max_research_freshness_signals,
    )

    return {
        "title": source_title or domain_text or "Untitled source",
        "url": resolved_url,
        "domain": domain_text or "unknown source",
        "search_snippet": (entry.get("snippet") or "").strip(),
        "findings": findings,
        "excerpt": page_excerpt,
        "freshness_signals": freshness_signals,
    }


def compare_research_sources(
    source_reports,
    *,
    research_stopwords,
    contradiction_term_groups,
    max_research_comparison_notes,
):
    agreements = []
    conflicts = []
    seen_notes = set()

    for left_index in range(len(source_reports)):
        for right_index in range(left_index + 1, len(source_reports)):
            left_source = source_reports[left_index]
            right_source = source_reports[right_index]
            pair_recorded_agreement = False
            pair_recorded_conflict = False

            for left_finding in left_source["findings"]:
                for right_finding in right_source["findings"]:
                    similarity = get_sentence_similarity(left_finding, right_finding, research_stopwords)
                    conflict_reason = describe_conflict_reason(
                        left_finding,
                        right_finding,
                        similarity,
                        research_stopwords=research_stopwords,
                        contradiction_term_groups=contradiction_term_groups,
                    )
                    if similarity < 0.45 and conflict_reason is None:
                        continue

                    note_key = (
                        left_source["url"],
                        right_source["url"],
                        clip_research_text(left_finding.lower(), 80),
                        clip_research_text(right_finding.lower(), 80),
                    )
                    if note_key in seen_notes:
                        continue

                    if not pair_recorded_conflict and conflict_reason is not None:
                        conflicts.append(
                            f"{left_source['title']} says \"{clip_research_text(left_finding, 160)}\" while {right_source['title']} says \"{clip_research_text(right_finding, 160)}\" ({conflict_reason})."
                        )
                        seen_notes.add(note_key)
                        pair_recorded_conflict = True
                        if len(conflicts) >= max_research_comparison_notes:
                            return agreements, conflicts
                        continue

                    if not pair_recorded_agreement and similarity >= 0.68 and conflict_reason is None:
                        agreements.append(
                            f"{left_source['title']} and {right_source['title']} both report that \"{clip_research_text(left_finding, 180)}\"."
                        )
                        seen_notes.add(note_key)
                        pair_recorded_agreement = True
                        if len(agreements) >= max_research_comparison_notes:
                            break

                if pair_recorded_agreement and pair_recorded_conflict:
                    break

    return agreements[:max_research_comparison_notes], conflicts[:max_research_comparison_notes]


def build_semantic_review_context(
    query,
    source_reports,
    *,
    max_research_sentences_per_source,
    max_research_semantic_context_chars,
):
    context_lines = [f"Research query: {query}", "Sources:"]

    for index, source in enumerate(source_reports, start=1):
        context_lines.append(f"{index}. {source['title']} ({source['domain']})")
        if source["search_snippet"]:
            context_lines.append(f"Search snippet: {clip_research_text(source['search_snippet'], 180)}")

        findings = source["findings"][:max_research_sentences_per_source]
        if findings:
            for finding in findings:
                context_lines.append(f"Claim: {clip_research_text(finding, 220)}")
        elif source["excerpt"]:
            context_lines.append(f"Excerpt: {clip_research_text(source['excerpt'], 220)}")

        context_lines.append("")

    context_text = "\n".join(context_lines).strip()
    if len(context_text) > max_research_semantic_context_chars:
        context_text = context_text[:max_research_semantic_context_chars].rstrip() + "\n... [truncated]"
    return context_text


def generate_semantic_research_review(
    query,
    source_reports,
    *,
    app_name,
    max_research_sentences_per_source,
    max_research_semantic_context_chars,
    generate_response_text_fn,
    build_response_payload_fn,
    parse_tool_call_fn,
    is_unhelpful_response_fn,
):
    if len(source_reports) < 2:
        return ""

    review_messages = [
        {
            "role": "system",
            "content": (
                f"You are {app_name} performing a semantic comparison of source notes for a research task. "
                "Use only the provided claims and excerpts. Do not call tools. Do not output JSON. "
                "Look for contradictions that require paraphrase matching, topic alignment, or multi-sentence interpretation beyond raw word opposites. "
                "Reply with exactly these sections and short bullets under each heading:\n"
                "Semantic conflicts:\n- ...\n"
                "Semantic agreements:\n- ...\n"
                "Long-range inconsistencies:\n- ...\n"
                "If a section has nothing solid, write '- None found.'"
            ),
        },
        {
            "role": "user",
            "content": build_semantic_review_context(
                query,
                source_reports,
                max_research_sentences_per_source=max_research_sentences_per_source,
                max_research_semantic_context_chars=max_research_semantic_context_chars,
            ),
        },
    ]

    review_response = generate_response_text_fn(review_messages)
    review_text = build_response_payload_fn(review_response)["response"].strip()
    if not review_text or parse_tool_call_fn(review_response) or is_unhelpful_response_fn(review_response):
        return ""
    return review_text


def build_freshness_review_context(query, source_reports, *, max_research_semantic_context_chars):
    context_lines = [f"Research query: {query}", "Source freshness signals:"]

    for index, source in enumerate(source_reports, start=1):
        context_lines.append(f"{index}. {source['title']} ({source['domain']})")
        context_lines.append(f"URL: {source['url']}")
        context_lines.append(f"Freshness signals: {format_freshness_signals(source.get('freshness_signals', []))}")
        if source["search_snippet"]:
            context_lines.append(f"Search snippet: {clip_research_text(source['search_snippet'], 180)}")
        context_lines.append("")

    context_text = "\n".join(context_lines).strip()
    if len(context_text) > max_research_semantic_context_chars:
        context_text = context_text[:max_research_semantic_context_chars].rstrip() + "\n... [truncated]"
    return context_text


def generate_research_freshness_review(
    query,
    source_reports,
    *,
    app_name,
    max_research_semantic_context_chars,
    generate_response_text_fn,
    build_response_payload_fn,
    parse_tool_call_fn,
    is_unhelpful_response_fn,
):
    if not source_reports:
        return ""

    review_messages = [
        {
            "role": "system",
            "content": (
                f"You are {app_name} evaluating whether research sources may be outdated. "
                "Use only the provided freshness signals and metadata. Do not invent publication dates, update dates, or certainty. "
                "If dates are missing or mixed, say so clearly. Do not call tools. Do not output JSON. "
                "Reply with exactly these sections and short bullets under each heading:\n"
                "Freshness assessment:\n- ...\n"
                "Freshness warning:\n- ...\n"
                "If a section has nothing specific, write '- None.'"
            ),
        },
        {
            "role": "user",
            "content": build_freshness_review_context(
                query,
                source_reports,
                max_research_semantic_context_chars=max_research_semantic_context_chars,
            ),
        },
    ]

    review_response = generate_response_text_fn(review_messages)
    review_text = build_response_payload_fn(review_response)["response"].strip()
    if not review_text or parse_tool_call_fn(review_response) or is_unhelpful_response_fn(review_response):
        return ""
    return review_text


def normalize_max_sources(max_sources, *, max_research_sources, max_search_results):
    if max_sources is None:
        return max_research_sources
    if isinstance(max_sources, bool):
        raise ValueError("The max_sources argument must be a positive integer.")
    if isinstance(max_sources, str) and max_sources.strip().isdigit():
        max_sources = int(max_sources.strip())
    if not isinstance(max_sources, int) or max_sources < 2:
        raise ValueError("The max_sources argument must be an integer greater than or equal to 2.")
    return min(max_sources, max_research_sources, max_search_results)


def parallel_research(
    query,
    max_sources=None,
    *,
    app_name,
    research_stopwords,
    contradiction_term_groups,
    max_search_results,
    max_fetch_bytes,
    max_research_sources,
    max_research_freshness_signals,
    max_research_excerpt_chars,
    max_research_sentences_per_source,
    max_research_comparison_notes,
    max_research_semantic_context_chars,
    strip_html_to_text_fn,
    generate_response_text_fn,
    build_response_payload_fn,
    parse_tool_call_fn,
    is_unhelpful_response_fn,
):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("The query argument must be a non-empty string.")

    query = query.strip()
    source_limit = normalize_max_sources(
        max_sources,
        max_research_sources=max_research_sources,
        max_search_results=max_search_results,
    )
    query_terms = build_research_query_terms(query, research_stopwords)
    search_entries = select_diverse_search_entries(
        search_public_web_entries(
            query,
            max_search_results=max_search_results,
            max_fetch_bytes=max_fetch_bytes,
            strip_html_to_text_fn=strip_html_to_text_fn,
        ),
        source_limit,
    )
    if not search_entries:
        return f"Parallel research for '{query}' could not find any public sources."

    source_reports = []
    failed_sources = []
    with ThreadPoolExecutor(max_workers=min(len(search_entries), source_limit)) as executor:
        future_map = {
            executor.submit(
                fetch_research_source,
                entry,
                query_terms,
                max_fetch_bytes=max_fetch_bytes,
                research_stopwords=research_stopwords,
                contradiction_term_groups=contradiction_term_groups,
                max_research_freshness_signals=max_research_freshness_signals,
                max_research_excerpt_chars=max_research_excerpt_chars,
                max_research_sentences_per_source=max_research_sentences_per_source,
                strip_html_to_text_fn=strip_html_to_text_fn,
            ): entry
            for entry in search_entries
        }
        for future in as_completed(future_map):
            entry = future_map[future]
            try:
                source_reports.append(future.result())
            except Exception as error:
                failed_sources.append(
                    {
                        "title": (entry.get("title") or entry.get("url") or "source").strip(),
                        "url": (entry.get("url") or "").strip(),
                        "error": str(error),
                    }
                )

    source_reports.sort(key=lambda report: report["title"].lower())
    agreements, conflicts = compare_research_sources(
        source_reports,
        research_stopwords=research_stopwords,
        contradiction_term_groups=contradiction_term_groups,
        max_research_comparison_notes=max_research_comparison_notes,
    )
    semantic_review = ""
    freshness_review = ""
    try:
        semantic_review = generate_semantic_research_review(
            query,
            source_reports,
            app_name=app_name,
            max_research_sentences_per_source=max_research_sentences_per_source,
            max_research_semantic_context_chars=max_research_semantic_context_chars,
            generate_response_text_fn=generate_response_text_fn,
            build_response_payload_fn=build_response_payload_fn,
            parse_tool_call_fn=parse_tool_call_fn,
            is_unhelpful_response_fn=is_unhelpful_response_fn,
        )
    except Exception:
        semantic_review = ""
    try:
        freshness_review = generate_research_freshness_review(
            query,
            source_reports,
            app_name=app_name,
            max_research_semantic_context_chars=max_research_semantic_context_chars,
            generate_response_text_fn=generate_response_text_fn,
            build_response_payload_fn=build_response_payload_fn,
            parse_tool_call_fn=parse_tool_call_fn,
            is_unhelpful_response_fn=is_unhelpful_response_fn,
        )
    except Exception:
        freshness_review = ""

    result_lines = [
        f"Parallel research query: {query}",
        f"Sources searched: {len(search_entries)}",
        f"Successful fetches: {len(source_reports)}",
    ]

    if agreements:
        result_lines.append("Areas of agreement:\n" + "\n".join(f"- {note}" for note in agreements))
    else:
        result_lines.append("Areas of agreement:\n- No strong overlap was detected automatically across the fetched sources.")

    if conflicts:
        result_lines.append("Potential conflicts:\n" + "\n".join(f"- {note}" for note in conflicts))
    else:
        result_lines.append("Potential conflicts:\n- No obvious conflicts were detected automatically across the fetched sources.")

    if semantic_review:
        result_lines.append("Semantic cross-check:\n" + semantic_review)
    else:
        result_lines.append("Semantic cross-check:\n- A model-based semantic review was not available for this research pass.")

    if freshness_review:
        result_lines.append("Source freshness review:\n" + freshness_review)

    if source_reports:
        source_lines = []
        for index, source in enumerate(source_reports, start=1):
            source_lines.append(f"{index}. {source['title']} ({source['domain']})")
            source_lines.append(f"   URL: {source['url']}")
            source_lines.append(f"   Freshness: {format_freshness_signals(source.get('freshness_signals', []))}")
            if source["search_snippet"]:
                source_lines.append(f"   Search snippet: {clip_research_text(source['search_snippet'], 180)}")
            if source["findings"]:
                for finding in source["findings"]:
                    source_lines.append(f"   - {clip_research_text(finding, 220)}")
            elif source["excerpt"]:
                source_lines.append(f"   - {source['excerpt']}")
        result_lines.append("Source findings:\n" + "\n".join(source_lines))

    if failed_sources:
        failed_lines = [
            f"- {failure['title']}: {failure['error']}"
            for failure in failed_sources[:max_research_comparison_notes]
        ]
        result_lines.append("Failed sources:\n" + "\n".join(failed_lines))

    result_lines.append(
        "Research guidance:\n- Prefer the agreement section for stable facts and inspect the conflict section before making a confident claim."
    )
    return "\n\n".join(result_lines)


def extract_text_urls(text, max_items):
    urls = []
    seen_urls = set()
    for match in re.findall(r"https?://\S+", text):
        normalized_url = match.rstrip(").,;]")
        if normalized_url in seen_urls:
            continue
        seen_urls.add(normalized_url)
        urls.append(normalized_url)
        if len(urls) >= max_items:
            break
    return urls


def extract_workspace_result_paths(text, max_items):
    paths = []
    seen_paths = set()
    for line in text.splitlines():
        match = re.match(r"\s*(?:\d+\.\s+)?([A-Za-z0-9_./-]+\.[A-Za-z0-9_+-]+)(?::\d+)?(?:\s|\||$)", line)
        if not match:
            continue

        path_value = match.group(1)
        if path_value in seen_paths:
            continue
        seen_paths.add(path_value)
        paths.append(path_value)
        if len(paths) >= max_items:
            break

    return paths


def fetch_public_web_content(url, *, max_fetch_bytes, user_agent=DEFAULT_USER_AGENT):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("The url argument must be a non-empty string.")

    normalized_url = url.strip()
    parsed_url = urlparse(normalized_url)
    if parsed_url.scheme not in {"http", "https"}:
        raise ValueError("Only http and https URLs are supported.")

    request = Request(normalized_url, headers={"User-Agent": user_agent})

    try:
        with urlopen(request, timeout=10) as response:
            raw_bytes = response.read(max_fetch_bytes)
            content_type = response.headers.get_content_type()
            charset = response.headers.get_content_charset() or "utf-8"
            final_url = response.geturl()
            header_values = {
                "date": response.headers.get("Date", ""),
                "last_modified": response.headers.get("Last-Modified", ""),
            }
    except HTTPError as error:
        raise ValueError(f"HTTP error {error.code} for {normalized_url}") from error
    except URLError as error:
        raise ValueError(f"Could not fetch {normalized_url}: {error.reason}") from error

    raw_text = raw_bytes.decode(charset, errors="replace")
    return {
        "url": final_url,
        "content_type": content_type,
        "raw_text": raw_text,
        "headers": header_values,
    }


def extract_html_title(raw_html, strip_html_to_text_fn):
    title_match = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw_html)
    if not title_match:
        return ""
    return strip_html_to_text_fn(title_match.group(1))


def extract_html_links(raw_html, base_url, max_browser_links, strip_html_to_text_fn):
    links = []
    seen_urls = set()
    for href, inner_html in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', raw_html):
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue

        absolute_url = urljoin(base_url, html.unescape(href).strip())
        parsed_url = urlparse(absolute_url)
        if parsed_url.scheme not in {"http", "https"}:
            continue
        if absolute_url in seen_urls:
            continue

        link_text = strip_html_to_text_fn(inner_html)
        if not link_text:
            link_text = absolute_url

        seen_urls.add(absolute_url)
        links.append({"text": link_text[:120], "url": absolute_url})
        if len(links) >= max_browser_links:
            break

    return links


def split_text_sections(page_text, max_section_chars):
    stripped_text = page_text.strip()
    if not stripped_text:
        return [""]

    paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", stripped_text) if paragraph.strip()]
    if not paragraphs:
        paragraphs = [stripped_text]

    sections = []
    current_section = ""
    for paragraph in paragraphs:
        candidate_section = paragraph if not current_section else current_section + "\n\n" + paragraph
        if current_section and len(candidate_section) > max_section_chars:
            sections.append(current_section)
            current_section = paragraph
        else:
            current_section = candidate_section

    if current_section:
        sections.append(current_section)

    normalized_sections = []
    for section in sections:
        if len(section) <= max_section_chars:
            normalized_sections.append(section)
            continue
        for start_index in range(0, len(section), max_section_chars):
            normalized_sections.append(section[start_index:start_index + max_section_chars].strip())

    return normalized_sections or [stripped_text[:max_section_chars]]


def normalize_section_value(section_value):
    if section_value is None:
        return 1
    if isinstance(section_value, bool):
        raise ValueError("The section argument must be a positive integer.")
    if isinstance(section_value, int):
        if section_value < 1:
            raise ValueError("The section argument must be a positive integer.")
        return section_value
    if isinstance(section_value, str) and section_value.strip().isdigit():
        parsed_value = int(section_value.strip())
        if parsed_value < 1:
            raise ValueError("The section argument must be a positive integer.")
        return parsed_value
    raise ValueError("The section argument must be a positive integer.")


def has_playwright_support():
    return importlib.util.find_spec("playwright") is not None


def format_browse_result(url, content_type, title_text, current_section, total_sections, section_text, links, render_mode):
    result_lines = [
        f"URL: {url}",
        f"Content-Type: {content_type}",
        f"Render-Mode: {render_mode}",
    ]
    if title_text:
        result_lines.append(f"Title: {title_text}")
    result_lines.append(f"Section: {current_section}/{total_sections}")

    if current_section < total_sections:
        result_lines.append(f"Scroll next: request section {current_section + 1}")
    if current_section > 1:
        result_lines.append(f"Scroll previous: request section {current_section - 1}")

    result_lines.append("Content:\n" + section_text.strip())

    if links:
        result_lines.append("Links on this page:\n" + "\n".join(f"- {link['text']}: {link['url']}" for link in links))

    return "\n".join(result_lines).strip()


def browse_webpage_static(
    url,
    section=1,
    *,
    max_fetch_bytes,
    max_browser_links,
    max_browser_section_chars,
    strip_html_to_text_fn,
    render_mode="static",
):
    requested_section = normalize_section_value(section)
    fetched_page = fetch_public_web_content(url, max_fetch_bytes=max_fetch_bytes)

    page_text = fetched_page["raw_text"]
    title_text = ""
    links = []
    if fetched_page["content_type"] == "text/html":
        title_text = extract_html_title(page_text, strip_html_to_text_fn)
        links = extract_html_links(page_text, fetched_page["url"], max_browser_links, strip_html_to_text_fn)
        page_text = strip_html_to_text_fn(page_text)

    sections = split_text_sections(page_text, max_browser_section_chars)
    total_sections = max(1, len(sections))
    current_section = min(requested_section, total_sections)
    section_text = sections[current_section - 1] if sections else ""

    return format_browse_result(
        fetched_page["url"],
        fetched_page["content_type"],
        title_text,
        current_section,
        total_sections,
        section_text,
        links,
        render_mode,
    )


def browse_webpage_live(
    url,
    section=1,
    *,
    max_browser_links,
    playwright_wait_ms,
    playwright_scroll_pixels,
):
    requested_section = normalize_section_value(section)
    if not isinstance(url, str) or not url.strip():
        raise ValueError("The url argument must be a non-empty string.")

    normalized_url = url.strip()
    parsed_url = urlparse(normalized_url)
    if parsed_url.scheme not in {"http", "https"}:
        raise ValueError("Only http and https URLs are supported.")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        try:
            page.goto(normalized_url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(playwright_wait_ms)

            for _ in range(max(0, requested_section - 1)):
                page.mouse.wheel(0, playwright_scroll_pixels)
                page.wait_for_timeout(playwright_wait_ms)

            snapshot = page.evaluate(
                r"""() => {
                    const step = Math.max(window.innerHeight * 0.85, 700);
                    const documentHeight = Math.max(
                        document.documentElement ? document.documentElement.scrollHeight : 0,
                        document.body ? document.body.scrollHeight : 0,
                        window.innerHeight,
                    );
                    const totalSections = Math.max(1, Math.ceil(documentHeight / step));

                    const seenTexts = new Set();
                    const textBlocks = [];
                    const selectors = ['main', 'article', 'section', 'h1', 'h2', 'h3', 'h4', 'p', 'li', 'pre', 'code', 'blockquote', 'td', 'th', 'div'];
                    for (const element of document.querySelectorAll(selectors.join(','))) {
                        const rect = element.getBoundingClientRect();
                        if (rect.bottom < -40 || rect.top > window.innerHeight + 40) {
                            continue;
                        }
                        const style = window.getComputedStyle(element);
                        if (style.display === 'none' || style.visibility === 'hidden') {
                            continue;
                        }
                        const text = (element.innerText || '').replace(/\s+/g, ' ').trim();
                        if (!text || text.length < 24) {
                            continue;
                        }
                        if (seenTexts.has(text)) {
                            continue;
                        }
                        seenTexts.add(text);
                        textBlocks.push(text);
                        if (textBlocks.length >= 24) {
                            break;
                        }
                    }

                    const seenLinks = new Set();
                    const links = [];
                    for (const anchor of document.querySelectorAll('a[href]')) {
                        const rect = anchor.getBoundingClientRect();
                        if (rect.bottom < -40 || rect.top > window.innerHeight + 40) {
                            continue;
                        }
                        const href = anchor.href || '';
                        if (!/^https?:/i.test(href) || seenLinks.has(href)) {
                            continue;
                        }
                        const text = ((anchor.innerText || anchor.textContent || '').replace(/\s+/g, ' ').trim() || href).slice(0, 120);
                        seenLinks.add(href);
                        links.push({ text, url: href });
                        if (links.length >= 8) {
                            break;
                        }
                    }

                    return {
                        url: window.location.href,
                        title: document.title || '',
                        totalSections,
                        text: textBlocks.join('\n\n').trim(),
                        links,
                    };
                }"""
            )
        finally:
            browser.close()

    section_text = snapshot.get("text", "").strip()
    if not section_text:
        section_text = "No readable text was visible in the current viewport. Try another section or a different link from this page."

    current_section = min(requested_section, max(1, int(snapshot.get("totalSections", requested_section) or requested_section)))
    total_sections = max(current_section, int(snapshot.get("totalSections", current_section) or current_section))
    links = snapshot.get("links", [])[:max_browser_links]

    return format_browse_result(
        snapshot.get("url", normalized_url),
        "text/html",
        snapshot.get("title", ""),
        current_section,
        total_sections,
        section_text,
        links,
        "live-browser",
    )


def browse_webpage(
    url,
    section=1,
    *,
    max_fetch_bytes,
    max_browser_links,
    max_browser_section_chars,
    playwright_wait_ms,
    playwright_scroll_pixels,
    strip_html_to_text_fn,
):
    if has_playwright_support():
        try:
            return browse_webpage_live(
                url,
                section,
                max_browser_links=max_browser_links,
                playwright_wait_ms=playwright_wait_ms,
                playwright_scroll_pixels=playwright_scroll_pixels,
            )
        except Exception:
            pass

    return browse_webpage_static(
        url,
        section,
        max_fetch_bytes=max_fetch_bytes,
        max_browser_links=max_browser_links,
        max_browser_section_chars=max_browser_section_chars,
        strip_html_to_text_fn=strip_html_to_text_fn,
        render_mode="static-fallback",
    )