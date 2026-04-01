import React, { useDeferredValue, useEffect, useRef, useState } from 'react';
import './App.css';
import SettingsPanel from './components/SettingsPanel';

const APP_NAME = 'Iguana';
const MID_SEARCH_TOOL_NAME = 'mid_search';
const PARALLEL_BATCH_TOOL_NAME = 'parallel_tool_batch';
const INITIAL_ASSISTANT_MESSAGE =
  `Hello! I'm ${APP_NAME}. I can help you with questions, write code, search the web, inspect the workspace, preview exact file patches before applying them, and search prior conversations by topic.`;
const SESSION_STORAGE_KEY = 'qwen-local-session-id';
const SIDEBAR_COLLAPSED_KEY = 'qwen-local-sidebar-collapsed';
const API_KEY_STORAGE_KEY = 'iguana-api-key';
const DEFAULT_AUTH_ERROR = 'API key required or invalid. Add it in Settings > Security, then retry the request.';

const FEATURE_CARDS = [
  {
    title: 'Patch Approval Loop',
    text: 'Diff previews stay pending until you approve them. The UI can now surface direct apply and discard actions.',
  },
  {
    title: 'Symbol Navigation',
    text: 'Function and class lookup now uses structure-aware symbol discovery instead of relying only on semantic text matching.',
  },
  {
    title: 'Conversation Memory',
    text: 'Past session search lets Iguana retrieve earlier work by topic without being limited to the current message window.',
  },
  {
    title: 'Secure API Access',
    text: 'Authenticated API requests now use a stored key so chat, history, and maintenance endpoints are not left open.',
  },
];

function formatToolName(toolName) {
  if (!toolName) {
    return '';
  }

  if (toolName === MID_SEARCH_TOOL_NAME) {
    return 'Mid-Search';
  }

  if (toolName === PARALLEL_BATCH_TOOL_NAME) {
    return 'Parallel Tools';
  }

  return toolName.replace(/_/g, ' ');
}

function formatToolStatus(toolName, status) {
  if (!toolName) {
    return status || '';
  }

  const label = formatToolName(toolName);
  if (status === 'running') {
    return `${label} running`;
  }
  if (status === 'error') {
    return `${label} failed`;
  }
  if (status === 'ok') {
    return `${label} complete`;
  }

  return status || '';
}

function getToolBadgeClassName(toolName, status = '') {
  const classNames = ['tool-badge'];
  if (toolName === MID_SEARCH_TOOL_NAME) {
    classNames.push('mid-search-badge');
  }

  if (toolName === PARALLEL_BATCH_TOOL_NAME) {
    classNames.push('parallel-tools-badge');
  }

  if (status === 'running') {
    classNames.push('tool-running');
  } else if (status === 'error') {
    classNames.push('tool-error');
  } else if (status === 'ok') {
    classNames.push('tool-complete');
  }

  return classNames.join(' ');
}

function buildToolEntryKey(toolName, batchId, batchIndex) {
  return [toolName || 'tool', batchId || 'single', batchIndex ?? 'na'].join(':');
}

function createToolEntry(toolData, fallbackIndex = 0) {
  const toolName = toolData.tool_name || toolData.toolName || '';
  const batchId = toolData.batch_id || toolData.batchId || null;
  const batchIndex = toolData.batch_index ?? toolData.batchIndex ?? fallbackIndex;
  const batchSize = toolData.batch_size ?? toolData.batchSize ?? null;
  const status = toolData.status || '';
  const activity = toolData.activity || '';

  return {
    key: buildToolEntryKey(toolName, batchId, batchIndex),
    toolName,
    batchId,
    batchIndex,
    batchSize,
    status,
    activity,
  };
}

function mergeToolEntries(existingEntries = [], incomingEntries = []) {
  const mergedEntries = [...existingEntries];
  for (const incomingEntry of incomingEntries) {
    const existingIndex = mergedEntries.findIndex((entry) => entry.key === incomingEntry.key);
    if (existingIndex >= 0) {
      mergedEntries[existingIndex] = { ...mergedEntries[existingIndex], ...incomingEntry };
    } else {
      mergedEntries.push(incomingEntry);
    }
  }

  return mergedEntries.sort((left, right) => {
    const leftBatch = left.batchId || '';
    const rightBatch = right.batchId || '';
    if (leftBatch !== rightBatch) {
      return leftBatch.localeCompare(rightBatch);
    }
    return (left.batchIndex ?? 0) - (right.batchIndex ?? 0);
  });
}

function extractActivityLog(toolTrace = []) {
  const seenActivities = new Set();
  const activityLog = [];
  for (const trace of toolTrace) {
    if (!trace?.activity || seenActivities.has(trace.activity)) {
      continue;
    }
    seenActivities.add(trace.activity);
    activityLog.push(trace.activity);
  }

  return activityLog;
}

function getToolEntriesFromTrace(toolTrace = []) {
  return mergeToolEntries([], toolTrace.map((trace, index) => createToolEntry(trace, index)));
}

function deriveToolUsed(toolEntries = [], fallbackToolUsed = null) {
  if (toolEntries.length > 1) {
    return PARALLEL_BATCH_TOOL_NAME;
  }
  if (toolEntries.length === 1) {
    return toolEntries[0].toolName;
  }
  return fallbackToolUsed;
}

function deriveMessageToolStatus(toolEntries = [], fallbackStatus = '') {
  if (toolEntries.length === 0) {
    return fallbackStatus;
  }

  if (toolEntries.length === 1) {
    const [toolEntry] = toolEntries;
    return formatToolStatus(toolEntry.toolName, toolEntry.status);
  }

  const runningCount = toolEntries.filter((toolEntry) => toolEntry.status === 'running').length;
  const errorCount = toolEntries.filter((toolEntry) => toolEntry.status === 'error').length;
  const completedCount = toolEntries.filter((toolEntry) => toolEntry.status === 'ok').length;

  if (runningCount > 0) {
    return `Parallel tools running (${runningCount}/${toolEntries.length} active)`;
  }
  if (errorCount > 0 && completedCount > 0) {
    return 'Parallel tools finished with errors';
  }
  if (errorCount > 0) {
    return 'Parallel tools failed';
  }
  if (completedCount === toolEntries.length) {
    return 'Parallel tools complete';
  }

  return fallbackStatus;
}

function extractPendingPreview(content) {
  if (!content) {
    return null;
  }

  const previewMatch = content.match(/Pending edit preview:\s*(edit-\d+-[0-9a-f]{8})/i);
  if (!previewMatch) {
    return null;
  }

  const pathMatch = content.match(/Path:\s*([^\n]+)/i);
  const actionMatch = content.match(/Action:\s*([^\n]+)/i);
  const changedLinesMatch = content.match(/Changed lines:\s*(\d+)/i);

  return {
    previewId: previewMatch[1],
    path: pathMatch ? pathMatch[1].trim() : '',
    action: actionMatch ? actionMatch[1].trim() : '',
    changedLines: changedLinesMatch ? Number(changedLinesMatch[1]) : null,
  };
}

function createInitialMessage(content = INITIAL_ASSISTANT_MESSAGE) {
  return {
    id: 0,
    role: 'assistant',
    content,
    thinking: '',
    activityLog: [],
    toolEntries: [],
    toolUsed: null,
    status: '',
    streaming: false,
  };
}

function formatUpdatedAt(updatedAt) {
  if (!updatedAt) {
    return 'Recent';
  }

  const parsedDate = new Date(updatedAt);
  if (Number.isNaN(parsedDate.getTime())) {
    return 'Recent';
  }

  return parsedDate.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function renderInlineLinks(text) {
  const parts = text.split(/(https?:\/\/[^\s,]+)/g);
  return parts.map((part, index) => {
    if (/^https?:\/\//.test(part)) {
      return (
        <a
          key={index}
          className="activity-link"
          href={part}
          target="_blank"
          rel="noreferrer"
        >
          {part}
        </a>
      );
    }

    return <React.Fragment key={index}>{part}</React.Fragment>;
  });
}

function TypewriterMessage({ thinking = '', content, streaming, activityLog = [], renderContent }) {
  const [displayedThinking, setDisplayedThinking] = useState(streaming ? '' : thinking);
  const [displayedContent, setDisplayedContent] = useState(streaming ? '' : content);

  useEffect(() => {
    if (thinking.length < displayedThinking.length) {
      setDisplayedThinking(thinking);
    }

    if (content.length < displayedContent.length) {
      setDisplayedContent(content);
    }
  }, [content, displayedContent, displayedThinking, thinking]);

  useEffect(() => {
    const pendingThinking = displayedThinking.length < thinking.length;
    const pendingContent = displayedContent.length < content.length;
    if (!pendingThinking && !pendingContent) {
      return undefined;
    }

    const remainingCharacters = pendingThinking
      ? thinking.length - displayedThinking.length
      : content.length - displayedContent.length;
    const nextChunk = remainingCharacters > 160 ? 4 : remainingCharacters > 80 ? 3 : remainingCharacters > 24 ? 2 : 1;
    const timeoutId = window.setTimeout(() => {
      if (pendingThinking) {
        setDisplayedThinking(thinking.slice(0, displayedThinking.length + nextChunk));
        return;
      }

      setDisplayedContent(content.slice(0, displayedContent.length + nextChunk));
    }, streaming ? 14 : 10);

    return () => {
      window.clearTimeout(timeoutId);
    };
  }, [content, displayedContent, displayedThinking, streaming, thinking]);

  const isTypingThinking = displayedThinking.length < thinking.length;
  const isTypingContent = !isTypingThinking && displayedContent.length < content.length;

  return (
    <>
      {(thinking || activityLog.length > 0) && (
        <div className="thinking-panel">
          <div className="thinking-label">Reasoning Stream</div>
          {activityLog.length > 0 && (
            <div className="thinking-activity">
              <div className="thinking-activity-label">Tool Activity</div>
              <div className="thinking-activity-list">
                {activityLog.map((activity, index) => (
                  <div key={`${activity}-${index}`} className="thinking-activity-item">
                    {renderInlineLinks(activity)}
                  </div>
                ))}
              </div>
            </div>
          )}
          {thinking && (
            <div className="thinking-content">
              {renderContent(displayedThinking)}
              {isTypingThinking && <span className="typewriter-cursor" aria-hidden="true" />}
            </div>
          )}
        </div>
      )}
      {renderContent(displayedContent)}
      {isTypingContent && <span className="typewriter-cursor" aria-hidden="true" />}
    </>
  );
}

export default function App() {
  const nextMessageIdRef = useRef(1);
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);

  const [apiKey, setApiKey] = useState(() => window.localStorage.getItem(API_KEY_STORAGE_KEY) || '');
  const [sessionId, setSessionId] = useState('');
  const [messages, setMessages] = useState([createInitialMessage()]);
  const [sessions, setSessions] = useState([]);
  const [healthSummary, setHealthSummary] = useState({
    session_count: 0,
    profile_notes: 0,
    auth_required: false,
    auth_scheme: 'none',
    allowed_origins: [],
    security_file: '',
  });
  const [authError, setAuthError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === 'true');
  const [sessionSearch, setSessionSearch] = useState('');
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [historyLoaded, setHistoryLoaded] = useState(false);

  const deferredSessionSearch = useDeferredValue(sessionSearch.trim().toLowerCase());

  const createMessage = (
    role,
    content,
    { thinking = '', activityLog = [], toolEntries = [], toolUsed = null, status = '', streaming = false } = {},
  ) => ({
    id: nextMessageIdRef.current++,
    role,
    content,
    thinking,
    activityLog,
    toolEntries,
    toolUsed,
    status,
    streaming,
  });

  const filteredSessions = sessions.filter((session) => {
    if (!deferredSessionSearch) {
      return true;
    }

    const haystack = [session.title, session.preview, session.session_id]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();
    return haystack.includes(deferredSessionSearch);
  });

  const currentSessionSummary = sessions.find((session) => session.session_id === sessionId) || null;
  const assistantMessageCount = messages.filter((message) => message.role === 'assistant').length;
  const userMessageCount = messages.filter((message) => message.role === 'user').length;

  let latestOperationalMessage = null;
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (
      message.role === 'assistant'
      && (message.toolEntries.length > 0 || message.status || message.activityLog.length > 0 || message.streaming)
    ) {
      latestOperationalMessage = message;
      break;
    }
  }

  let latestPendingPreview = null;
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (message.role !== 'assistant') {
      continue;
    }

    const preview = extractPendingPreview(message.content);
    if (preview) {
      latestPendingPreview = preview;
      break;
    }
  }

  const activeToolEntries = latestOperationalMessage?.toolEntries || [];
  const activeActivityLog = latestOperationalMessage?.activityLog || [];

  const buildApiHeaders = (headers = {}) => {
    const nextHeaders = { ...headers };
    if (apiKey.trim()) {
      nextHeaders.Authorization = `Bearer ${apiKey.trim()}`;
    }
    return nextHeaders;
  };

  const readErrorMessage = async (response, fallbackMessage) => {
    try {
      const payload = await response.json();
      if (typeof payload?.detail === 'string' && payload.detail.trim()) {
        return payload.detail.trim();
      }
    } catch {
      // Fall back when the response body is not JSON.
    }

    return `${fallbackMessage}: ${response.status}`;
  };

  const handleAuthFailure = (detail = DEFAULT_AUTH_ERROR) => {
    setAuthError(detail);
    setSettingsOpen(true);
  };

  const apiFetch = async (resource, init = {}) => {
    const response = await fetch(resource, {
      ...init,
      headers: buildApiHeaders(init.headers || {}),
    });

    if (response.status === 401) {
      handleAuthFailure(await readErrorMessage(response.clone(), DEFAULT_AUTH_ERROR));
      return response;
    }

    if (response.ok) {
      setAuthError('');
    }

    return response;
  };

  const scrollToBottom = (behavior = 'smooth') => {
    messagesEndRef.current?.scrollIntoView({ behavior, block: 'end' });
  };

  const updateMessage = (messageId, updater) => {
    setMessages((previousMessages) => previousMessages.map((message) => {
      if (message.id !== messageId) {
        return message;
      }

      return typeof updater === 'function' ? updater(message) : { ...message, ...updater };
    }));
  };

  const hydrateMessages = (historyMessages) => {
    if (!Array.isArray(historyMessages) || historyMessages.length === 0) {
      nextMessageIdRef.current = 1;
      setMessages([createInitialMessage()]);
      return;
    }

    const restoredMessages = historyMessages.map((message, index) => {
      const rawToolTrace = Array.isArray(message.tool_trace) ? message.tool_trace : [];
      const toolEntries = getToolEntriesFromTrace(rawToolTrace);

      return {
        id: index,
        role: message.role,
        content: message.content || '',
        thinking: message.thinking || '',
        activityLog: extractActivityLog(rawToolTrace),
        toolEntries,
        toolUsed: deriveToolUsed(toolEntries, message.tool_used || null),
        status: '',
        streaming: false,
      };
    });

    nextMessageIdRef.current = restoredMessages.length;
    setMessages(restoredMessages);
  };

  const refreshSidebarData = async () => {
    const [sessionsResponse, healthResponse] = await Promise.all([
      apiFetch('/api/sessions'),
      apiFetch('/api/health'),
    ]);

    if (!sessionsResponse.ok) {
      throw new Error(await readErrorMessage(sessionsResponse, 'Failed to load sessions'));
    }
    if (!healthResponse.ok) {
      throw new Error(await readErrorMessage(healthResponse, 'Failed to load health summary'));
    }

    const sessionsData = await sessionsResponse.json();
    const healthData = await healthResponse.json();

    setSessions(Array.isArray(sessionsData.sessions) ? sessionsData.sessions : []);
    setHealthSummary({
      session_count: healthData.session_count || 0,
      profile_notes: healthData.profile_notes || 0,
      auth_required: healthData.auth_required !== false,
      auth_scheme: healthData.auth_scheme || 'api_key',
      allowed_origins: Array.isArray(healthData.allowed_origins) ? healthData.allowed_origins : [],
      security_file: healthData.security_file || '',
    });
  };

  const loadSessionHistory = async (targetSessionId) => {
    if (!targetSessionId) {
      nextMessageIdRef.current = 1;
      setMessages([createInitialMessage()]);
      setSessionId('');
      setHistoryLoaded(true);
      return;
    }

    setHistoryLoaded(false);
    const response = await apiFetch(`/api/history/${targetSessionId}`);
    if (!response.ok) {
      throw new Error(await readErrorMessage(response, 'Failed to load session history'));
    }

    const data = await response.json();
    hydrateMessages(data.messages);
    setSessionId(data.session_id || targetSessionId);
    setHistoryLoaded(true);
  };

  useEffect(() => {
    window.localStorage.setItem(API_KEY_STORAGE_KEY, apiKey);
  }, [apiKey]);

  useEffect(() => {
    if (sessionId) {
      window.localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
    } else {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
    }
  }, [sessionId]);

  useEffect(() => {
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, sidebarCollapsed ? 'true' : 'false');
  }, [sidebarCollapsed]);

  useEffect(() => {
    scrollToBottom(messages.length > 1 ? 'smooth' : 'auto');
  }, [messages]);

  useEffect(() => {
    const inputElement = inputRef.current;
    if (!inputElement) {
      return;
    }

    inputElement.style.height = 'auto';
    inputElement.style.height = `${Math.min(inputElement.scrollHeight, 180)}px`;
  }, [input]);

  useEffect(() => {
    let cancelled = false;

    const initialize = async () => {
      try {
        await refreshSidebarData();
        if (!cancelled) {
          setHistoryLoaded(true);
        }
      } catch (error) {
        console.error('Error initializing WebUI:', error);
        if (!cancelled) {
          nextMessageIdRef.current = 1;
          setMessages([createInitialMessage(`Unable to initialize the WebUI. ${error.message || 'Check the backend connection and retry.'}`)]);
          setSessionId('');
          setHistoryLoaded(true);
        }
      }
    };

    initialize();

    return () => {
      cancelled = true;
    };
  }, []);

  const applyStreamEvent = (assistantMessageId, event) => {
    if (event.type === 'session' && event.session_id) {
      setSessionId(event.session_id);
      return;
    }

    if (event.type === 'status') {
      updateMessage(assistantMessageId, (message) => ({
        ...message,
        status: event.message || message.status,
      }));
      return;
    }

    if (event.type === 'tool') {
      updateMessage(assistantMessageId, (message) => {
        const toolEntries = mergeToolEntries(message.toolEntries || [], [createToolEntry(event)]);
        const activityLog = event.activity && !message.activityLog.includes(event.activity)
          ? [...message.activityLog, event.activity]
          : message.activityLog;

        return {
          ...message,
          activityLog,
          toolEntries,
          toolUsed: deriveToolUsed(toolEntries, event.tool_name || message.toolUsed),
          status: deriveMessageToolStatus(toolEntries, message.status),
        };
      });
      return;
    }

    if (event.type === 'delta') {
      updateMessage(assistantMessageId, (message) => ({
        ...message,
        thinking: event.thinking || '',
        content: event.response || '',
        toolUsed: event.tool_used || message.toolUsed,
        status: '',
      }));
      return;
    }

    if (event.type === 'final') {
      const traceEntries = getToolEntriesFromTrace(Array.isArray(event.tool_trace) ? event.tool_trace : []);
      updateMessage(assistantMessageId, (message) => ({
        ...message,
        thinking: event.thinking || '',
        content: event.response || '',
        activityLog: traceEntries.length > 0 ? extractActivityLog(event.tool_trace) : message.activityLog,
        toolEntries: traceEntries.length > 0 ? traceEntries : message.toolEntries,
        toolUsed: deriveToolUsed(traceEntries, event.tool_used || message.toolUsed),
        status: '',
        streaming: false,
      }));
    }
  };

  const consumeChatStream = async (response, assistantMessageId) => {
    if (!response.body) {
      throw new Error('The browser did not expose a readable response stream.');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });

      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (!line.trim()) {
          continue;
        }

        const event = JSON.parse(line);
        if (event.type === 'error') {
          throw new Error(event.error || 'Unknown streaming error');
        }

        applyStreamEvent(assistantMessageId, event);
      }

      if (done) {
        break;
      }
    }

    if (buffer.trim()) {
      const event = JSON.parse(buffer);
      if (event.type === 'error') {
        throw new Error(event.error || 'Unknown streaming error');
      }
      applyStreamEvent(assistantMessageId, event);
    }
  };

  const submitUserMessage = async (messageText) => {
    const prompt = (typeof messageText === 'string' ? messageText : input).trim();
    if (!prompt || loading || !historyLoaded) {
      return;
    }

    const nextUserMessage = createMessage('user', prompt);
    const nextAssistantMessage = createMessage(
      'assistant',
      '',
      { thinking: '', toolEntries: [], toolUsed: null, status: 'Connecting...', streaming: true },
    );

    setInput('');
    setMessages((previousMessages) => [...previousMessages, nextUserMessage, nextAssistantMessage]);
    setLoading(true);

    try {
      const response = await apiFetch('/api/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ message: prompt, session_id: sessionId || null }),
      });

      if (!response.ok) {
        throw new Error(await readErrorMessage(response, 'Failed to stream response'));
      }

      await consumeChatStream(response, nextAssistantMessage.id);
      await refreshSidebarData();
    } catch (error) {
      console.error('Streaming error:', error);
      updateMessage(nextAssistantMessage.id, {
        content: `Error communicating with server: ${error.message}`,
        thinking: '',
        activityLog: [],
        toolEntries: [],
        status: '',
        streaming: false,
      });
    } finally {
      setLoading(false);
      inputRef.current?.focus();
    }
  };

  const handleSendMessage = async () => {
    await submitUserMessage(input);
  };

  const handleNewChat = () => {
    if (loading) {
      return;
    }

    nextMessageIdRef.current = 1;
    setMessages([createInitialMessage()]);
    setSessionId('');
    setInput('');
    setHistoryLoaded(true);
    inputRef.current?.focus();
  };

  const handleSelectSession = async (targetSessionId) => {
    if (loading || !targetSessionId || targetSessionId === sessionId) {
      return;
    }

    try {
      await loadSessionHistory(targetSessionId);
    } catch (error) {
      console.error('Error switching sessions:', error);
      setHistoryLoaded(true);
    }
  };

  const handleDeleteSession = async (targetSessionId) => {
    if (loading || !targetSessionId || targetSessionId === sessionId) {
      return;
    }

    if (!window.confirm('Delete this saved chat? This cannot be undone.')) {
      return;
    }

    try {
      const response = await apiFetch('/api/session/delete', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ session_id: targetSessionId }),
      });

      if (!response.ok) {
        throw new Error(await readErrorMessage(response, 'Failed to delete session'));
      }

      await refreshSidebarData();
    } catch (error) {
      console.error('Error deleting session:', error);
    }
  };

  const handleClearHistory = async () => {
    if (!window.confirm('Clear the current chat?')) {
      return;
    }

    try {
      if (sessionId) {
        const response = await apiFetch('/api/clear', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ session_id: sessionId }),
        });

        if (!response.ok) {
          throw new Error(await readErrorMessage(response, 'Failed to clear history'));
        }
      }

      handleNewChat();
      await refreshSidebarData();
    } catch (error) {
      console.error('Error clearing history:', error);
    }
  };

  const handleClearProfileMemory = async () => {
    try {
      const response = await apiFetch('/api/profile/clear', { method: 'POST' });
      if (!response.ok) {
        throw new Error(await readErrorMessage(response, 'Failed to clear profile memory'));
      }
      await refreshSidebarData();
    } catch (error) {
      console.error('Error clearing profile memory:', error);
    }
  };

  const handleRetryAuthentication = async () => {
    try {
      await refreshSidebarData();
      setAuthError('');
    } catch (error) {
      console.error('Error retrying authenticated connection:', error);
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      handleSendMessage();
    }
  };

  const handleApplyPreview = async (previewId) => {
    await submitUserMessage(`Apply ${previewId}`);
  };

  const handleDiscardPreview = async (previewId) => {
    await submitUserMessage(`Discard ${previewId}`);
  };

  const renderMessageContent = (content) => {
    const parts = content.split(/(```[\s\S]*?```)/g);

    return parts.map((part, index) => {
      if (part.startsWith('```')) {
        const code = part.replace(/```/g, '').trim();
        return (
          <pre key={index}>
            <code>{code}</code>
          </pre>
        );
      }

      const lines = part.split('\n');
      return (
        <span key={index}>
          {lines.map((line, lineIndex) => (
            <React.Fragment key={lineIndex}>
              {line}
              {lineIndex < lines.length - 1 && <br />}
            </React.Fragment>
          ))}
        </span>
      );
    });
  };

  return (
    <div className={`app-shell ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
      {!sidebarCollapsed && (
        <aside className="sidebar">
          <div className="brand-card">
            <div className="brand-mark">IG</div>
            <div className="brand-copy">
              <div className="brand-overline">Local Workspace Agent</div>
              <div className="brand-title">{APP_NAME}</div>
            </div>
          </div>

          <div className="sidebar-actions">
            <button className="sidebar-primary-button" onClick={handleNewChat} disabled={loading} type="button">
              + New Chat
            </button>
            <button
              className={`sidebar-icon-button ${settingsOpen ? 'active' : ''}`}
              onClick={() => setSettingsOpen((isOpen) => !isOpen)}
              aria-label={settingsOpen ? 'Close settings' : 'Open settings'}
              type="button"
            >
              {settingsOpen ? '✕ Close' : '⚙ Settings'}
            </button>
            <button
              className="sidebar-icon-button"
              onClick={() => setSidebarCollapsed(true)}
              aria-label="Collapse sidebar"
              type="button"
            >
              ‹‹
            </button>
          </div>

          <div className="sidebar-panel sidebar-stats-grid">
            <div className="mini-stat-card">
              <div className="mini-stat-label">Saved Chats</div>
              <div className="mini-stat-value">{healthSummary.session_count}</div>
            </div>
            <div className="mini-stat-card">
              <div className="mini-stat-label">Memory Notes</div>
              <div className="mini-stat-value">{healthSummary.profile_notes}</div>
            </div>
          </div>

          <div className="sidebar-panel">
            <div className="sidebar-panel-header compact">
              <div className="panel-kicker">Session Finder</div>
              <div className="panel-title">Previous Chats</div>
            </div>
            <input
              className="search-field"
              type="text"
              value={sessionSearch}
              onChange={(event) => setSessionSearch(event.target.value)}
              placeholder="Search chats..."
            />
          </div>

          <div className="conversation-list">
            {filteredSessions.length === 0 ? (
              <div className="sidebar-empty-state">
                {sessionSearch.trim() ? 'No sessions match this filter.' : 'No saved chats yet.'}
              </div>
            ) : (
              filteredSessions.map((session) => (
                <button
                  key={session.session_id}
                  className={`conversation-item ${session.session_id === sessionId ? 'active' : ''}`}
                  onClick={() => handleSelectSession(session.session_id)}
                  disabled={loading}
                  type="button"
                >
                  <div className="conversation-card-header">
                    <div className="conversation-title">{session.title}</div>
                    {session.session_id !== sessionId && (
                      <button
                        aria-label={`Delete ${session.title}`}
                        className="conversation-delete-button"
                        onClick={(event) => {
                          event.stopPropagation();
                          handleDeleteSession(session.session_id);
                        }}
                        disabled={loading}
                        type="button"
                      >
                        Delete
                      </button>
                    )}
                  </div>
                  <div className="conversation-preview">{session.preview || 'No preview available yet.'}</div>
                  <div className="conversation-meta-row">
                    <span>{formatUpdatedAt(session.updated_at)}</span>
                    <span>{session.message_count} msgs</span>
                  </div>
                </button>
              ))
            )}
          </div>
        </aside>
      )}

      <main className="workspace-shell">
        {sidebarCollapsed && (
          <div className="workspace-topbar">
            <button
              className="sidebar-restore-button"
              onClick={() => setSidebarCollapsed(false)}
              aria-label="Expand sidebar"
              type="button"
            >
              Open Sidebar
            </button>
          </div>
        )}
        <div className="conversation-layout">
          <section className="chat-stage full-width">
            <div className="chat-surface">
              {authError && (
                <div className="auth-banner" role="alert">
                  <div className="auth-banner-copy">{authError}</div>
                  <button className="message-action-button ghost" onClick={() => setSettingsOpen(true)} type="button">
                    Update API Key
                  </button>
                </div>
              )}
              <div className="messages-container">
                {messages.map((message) => {
                  const messageToolEntries = message.toolEntries.length > 0
                    ? message.toolEntries
                    : message.toolUsed
                      ? [{ key: `${message.id}:${message.toolUsed}`, toolName: message.toolUsed, status: '' }]
                      : [];
                  const pendingPreview = message.role === 'assistant' ? extractPendingPreview(message.content) : null;

                  return (
                    <div key={message.id} className={`message ${message.role}`}>
                      <div className="message-row">
                        <div className="message-avatar">
                          {message.role === 'assistant' ? 'IG' : 'YOU'}
                        </div>
                        <div className={`message-bubble ${message.streaming ? 'typing' : ''}`}>
                          {(messageToolEntries.length > 0 || message.status) && (
                            <div className="message-meta-row">
                              <span className="message-meta-label">
                                {message.role === 'assistant' ? 'Iguana' : 'You'}
                              </span>
                              <div className="message-meta-badges">
                                {messageToolEntries.map((toolEntry) => (
                                  <div key={toolEntry.key || toolEntry.toolName} className={getToolBadgeClassName(toolEntry.toolName, toolEntry.status)}>
                                    {formatToolName(toolEntry.toolName)}
                                  </div>
                                ))}
                                {message.status && <div className="status-badge">{message.status}</div>}
                              </div>
                            </div>
                          )}
                          <div className="message-content">
                            <TypewriterMessage
                              content={message.content}
                              thinking={message.thinking}
                              activityLog={message.activityLog}
                              streaming={message.streaming}
                              renderContent={renderMessageContent}
                            />
                          </div>
                          {pendingPreview && !message.streaming && (
                            <div className="message-action-row">
                              <div className="message-action-copy">
                                Preview {pendingPreview.previewId}
                                {pendingPreview.path ? ` targets ${pendingPreview.path}` : ''}
                                {pendingPreview.changedLines !== null ? ` with ${pendingPreview.changedLines} changed lines.` : '.'}
                              </div>
                              <div className="message-action-buttons">
                                <button
                                  className="message-action-button primary"
                                  type="button"
                                  onClick={() => handleApplyPreview(pendingPreview.previewId)}
                                  disabled={loading || !historyLoaded}
                                >
                                  Apply Preview
                                </button>
                                <button
                                  className="message-action-button ghost"
                                  type="button"
                                  onClick={() => handleDiscardPreview(pendingPreview.previewId)}
                                  disabled={loading || !historyLoaded}
                                >
                                  Discard
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
                <div ref={messagesEndRef} />
              </div>

              <div className="composer-shell">
                <div className="input-container">
                  <div className="input-wrapper">
                    <textarea
                      ref={inputRef}
                      className="input-field"
                      placeholder={historyLoaded ? 'Message Iguana...' : 'Loading session history...'}
                      value={input}
                      onChange={(event) => setInput(event.target.value)}
                      onKeyDown={handleKeyDown}
                      disabled={loading || !historyLoaded}
                      rows={1}
                    />
                    <button
                      className="send-button"
                      onClick={handleSendMessage}
                      disabled={loading || !input.trim() || !historyLoaded}
                      type="button"
                    >
                      {loading ? <div className="loading-spinner"></div> : 'Send ↑'}
                    </button>
                  </div>
                  <div className="composer-footer">
                    <span>Shift+Enter for new line</span>
                    <span>{loading ? 'Streaming…' : historyLoaded ? 'Ready' : 'Loading session'}</span>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>
      </main>

      <SettingsPanel
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        loading={loading}
        historyLoaded={historyLoaded}
        sessionId={sessionId}
        healthSummary={healthSummary}
        currentSessionSummary={currentSessionSummary}
        messageCount={messages.length}
        assistantMessageCount={assistantMessageCount}
        userMessageCount={userMessageCount}
        apiKey={apiKey}
        authError={authError}
        activeToolEntries={activeToolEntries}
        activeActivityLog={activeActivityLog}
        latestPendingPreview={latestPendingPreview}
        featureCards={FEATURE_CARDS}
        formatUpdatedAt={formatUpdatedAt}
        formatToolName={formatToolName}
        formatToolStatus={formatToolStatus}
        getToolBadgeClassName={getToolBadgeClassName}
        onApiKeyChange={setApiKey}
        onRetryAuthentication={handleRetryAuthentication}
        onClearHistory={handleClearHistory}
        onClearProfileMemory={handleClearProfileMemory}
        onApplyPreview={handleApplyPreview}
        onDiscardPreview={handleDiscardPreview}
      />
    </div>
  );
}