import React, { useEffect, useMemo, useState } from 'react';

const BASE_TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'session', label: 'Session' },
  { id: 'security', label: 'Security' },
  { id: 'activity', label: 'Activity' },
  { id: 'pending', label: 'Pending' },
];

export default function SettingsPanel({
  open,
  onClose,
  loading,
  historyLoaded,
  sessionId,
  healthSummary,
  currentSessionSummary,
  messageCount,
  assistantMessageCount,
  userMessageCount,
  apiKey,
  authError,
  activeToolEntries,
  activeActivityLog,
  latestPendingPreview,
  featureCards,
  formatUpdatedAt,
  formatToolName,
  formatToolStatus,
  getToolBadgeClassName,
  onApiKeyChange,
  onRetryAuthentication,
  onClearHistory,
  onClearProfileMemory,
  onApplyPreview,
  onDiscardPreview,
}) {
  const [activeTab, setActiveTab] = useState('overview');

  const availableTabs = useMemo(() => (
    BASE_TABS.filter((tab) => tab.id !== 'pending' || latestPendingPreview)
  ), [latestPendingPreview]);

  useEffect(() => {
    if (!availableTabs.some((tab) => tab.id === activeTab)) {
      setActiveTab('overview');
    }
  }, [activeTab, availableTabs]);

  useEffect(() => {
    if (!open) {
      return undefined;
    }

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [onClose, open]);

  if (!open) {
    return null;
  }

  return (
    <div className="settings-overlay" onClick={onClose} role="presentation">
      <aside
        aria-label="Workspace settings"
        className="settings-drawer"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="settings-drawer-header">
          <div>
            <div className="panel-kicker">Workspace Settings</div>
            <h2 className="settings-drawer-title">Control the rest of the workspace from one place.</h2>
            <p className="settings-drawer-copy">
              Secondary panels live here so the main screen stays focused on chat instead of forcing a long stacked scroll.
            </p>
          </div>
          <button className="settings-close-button" onClick={onClose} type="button">
            Close
          </button>
        </div>

        <div className="settings-tab-row" role="tablist" aria-label="Settings sections">
          {availableTabs.map((tab) => (
            <button
              key={tab.id}
              aria-selected={activeTab === tab.id}
              className={`settings-tab ${activeTab === tab.id ? 'active' : ''}`}
              onClick={() => setActiveTab(tab.id)}
              role="tab"
              type="button"
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="settings-drawer-body">
          {activeTab === 'overview' && (
            <div className="settings-stack">
              <section className="settings-section-card settings-hero-card">
                <div className="deck-kicker">Studio Surface</div>
                <h3 className="settings-hero-title">A sharper control room for workspace-heavy sessions.</h3>
                <p className="settings-drawer-copy">
                  Chat stays on the main page. Workspace status and tooling context now live in settings where they do not compete with the conversation area.
                </p>
                <div className="deck-chip-row">
                  <span className="deck-chip">{historyLoaded ? 'Session ready' : 'Loading history'}</span>
                  <span className="deck-chip">{sessionId ? `Session ${sessionId}` : 'Draft session'}</span>
                  <span className="deck-chip">{loading ? 'Streaming response' : 'Idle'}</span>
                </div>
              </section>

              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Snapshot</div>
                  <div className="panel-title">Workspace overview</div>
                </div>
                <div className="settings-summary-grid">
                  <div className="mini-stat-card">
                    <div className="mini-stat-label">Turns in View</div>
                    <div className="mini-stat-value">{messageCount}</div>
                  </div>
                  <div className="mini-stat-card">
                    <div className="mini-stat-label">Saved Chats</div>
                    <div className="mini-stat-value">{healthSummary.session_count}</div>
                  </div>
                  <div className="mini-stat-card">
                    <div className="mini-stat-label">Assistant Turns</div>
                    <div className="mini-stat-value">{assistantMessageCount}</div>
                  </div>
                  <div className="mini-stat-card">
                    <div className="mini-stat-label">Memory Notes</div>
                    <div className="mini-stat-value">{healthSummary.profile_notes}</div>
                  </div>
                </div>
              </section>

              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Built-In Moves</div>
                  <div className="panel-title">Feature surface</div>
                </div>
                <div className="feature-card-list">
                  {featureCards.map((feature) => (
                    <div key={feature.title} className="feature-card">
                      <div className="feature-title">{feature.title}</div>
                      <div className="feature-copy">{feature.text}</div>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          {activeTab === 'session' && (
            <div className="settings-stack">
              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Current Session</div>
                  <div className="panel-title">{currentSessionSummary?.title || 'Draft workspace conversation'}</div>
                </div>
                <div className="rail-copy">
                  {currentSessionSummary?.preview || 'This session has not been archived yet. Once the conversation is stored, its summary will appear here.'}
                </div>
                <div className="settings-meta-grid">
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Session ID</span>
                    <strong>{sessionId || 'Draft'}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Updated</span>
                    <strong>{currentSessionSummary ? formatUpdatedAt(currentSessionSummary.updated_at) : 'Not saved yet'}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Visible Turns</span>
                    <strong>{currentSessionSummary?.message_count || messageCount}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">User Turns</span>
                    <strong>{userMessageCount}</strong>
                  </div>
                </div>
              </section>

              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Maintenance</div>
                  <div className="panel-title">Session controls</div>
                </div>
                <div className="settings-row">
                  <span>Streaming Replies</span>
                  <strong>{loading ? 'Active' : 'Ready'}</strong>
                </div>
                <div className="settings-row">
                  <span>History State</span>
                  <strong>{historyLoaded ? 'Loaded' : 'Loading'}</strong>
                </div>
                <div className="settings-action-stack">
                  <button className="sidebar-secondary-button" onClick={onClearHistory} disabled={loading} type="button">
                    Clear Current Chat
                  </button>
                  <button className="sidebar-secondary-button" onClick={onClearProfileMemory} disabled={loading} type="button">
                    Forget Remembered Notes
                  </button>
                </div>
              </section>
            </div>
          )}

          {activeTab === 'security' && (
            <div className="settings-stack">
              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Security Gate</div>
                  <div className="panel-title">API access mode</div>
                </div>
                <div className={`security-status-card ${authError ? 'alert' : 'ready'}`}>
                  <div className="security-status-title">
                    {authError ? 'Authentication needs attention' : healthSummary.auth_required ? 'Authenticated requests are ready' : 'Local access is open'}
                  </div>
                  <div className="rail-copy">
                    {authError || (healthSummary.auth_required
                      ? 'This backend requires a valid key through Authorization: Bearer or X-API-Key.'
                      : 'API key auth is currently disabled, so the WebUI can talk to the local backend without extra setup.')}
                  </div>
                </div>
                <div className="security-form">
                  <label className="settings-meta-label" htmlFor="settings-api-key">API Key</label>
                  <input
                    id="settings-api-key"
                    className="search-field"
                    type="password"
                    autoComplete="off"
                    spellCheck="false"
                    value={apiKey}
                    onChange={(event) => onApiKeyChange(event.target.value)}
                    placeholder={healthSummary.auth_required ? 'Paste the Iguana API key' : 'Optional unless API auth is enabled'}
                  />
                  <div className="rail-copy subdued">
                    {healthSummary.auth_required
                      ? 'The key is stored in this browser so the WebUI can authenticate chat, history, and maintenance requests.'
                      : 'You only need to store a key here if you later enable API-key protection on the backend.'}
                  </div>
                </div>
                <div className="settings-action-stack">
                  <button className="sidebar-secondary-button" onClick={onRetryAuthentication} disabled={loading} type="button">
                    {healthSummary.auth_required ? 'Retry Authenticated Connection' : 'Refresh Backend Status'}
                  </button>
                </div>
              </section>

              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Security Posture</div>
                  <div className="panel-title">Backend enforcement</div>
                </div>
                <div className="settings-meta-grid">
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Auth Required</span>
                    <strong>{healthSummary.auth_required ? 'Yes' : 'No'}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Auth Scheme</span>
                    <strong>{healthSummary.auth_scheme || 'api_key'}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Allowed Origins</span>
                    <strong>{healthSummary.allowed_origins?.length || 0}</strong>
                  </div>
                  <div className="settings-meta-card wide">
                    <span className="settings-meta-label">Security File</span>
                    <strong>{healthSummary.security_file || 'Configured on the server host'}</strong>
                  </div>
                </div>
              </section>
            </div>
          )}

          {activeTab === 'activity' && (
            <div className="settings-stack">
              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Live Activity</div>
                  <div className="panel-title">Tool flow in the active turn</div>
                </div>
                {activeToolEntries.length === 0 ? (
                  <div className="rail-copy subdued">No tool activity in the latest turn yet.</div>
                ) : (
                  <div className="tool-entry-list">
                    {activeToolEntries.map((toolEntry) => (
                      <div key={toolEntry.key} className="tool-entry-item">
                        <div className="tool-entry-head">
                          <span className={getToolBadgeClassName(toolEntry.toolName, toolEntry.status)}>
                            {formatToolName(toolEntry.toolName)}
                          </span>
                          <span className="tool-entry-state">{formatToolStatus(toolEntry.toolName, toolEntry.status) || 'Queued'}</span>
                        </div>
                        {toolEntry.activity && <div className="tool-entry-copy">{toolEntry.activity}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="settings-section-card">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Activity Feed</div>
                  <div className="panel-title">Recent status notes</div>
                </div>
                {activeActivityLog.length === 0 ? (
                  <div className="rail-copy subdued">No activity notes have been recorded yet.</div>
                ) : (
                  <div className="settings-activity-list">
                    {activeActivityLog.map((activity, index) => (
                      <div key={`${activity}-${index}`} className="settings-activity-item">
                        {activity}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}

          {activeTab === 'pending' && latestPendingPreview && (
            <div className="settings-stack">
              <section className="settings-section-card pending-panel">
                <div className="sidebar-panel-header compact">
                  <div className="panel-kicker">Pending Edit</div>
                  <div className="panel-title">{latestPendingPreview.path || 'Workspace file preview ready'}</div>
                </div>
                <div className="settings-meta-grid">
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Preview ID</span>
                    <strong>{latestPendingPreview.previewId}</strong>
                  </div>
                  <div className="settings-meta-card">
                    <span className="settings-meta-label">Action</span>
                    <strong>{latestPendingPreview.action || 'Edit preview'}</strong>
                  </div>
                  <div className="settings-meta-card wide">
                    <span className="settings-meta-label">Changed Lines</span>
                    <strong>{latestPendingPreview.changedLines ?? 'Pending count'}</strong>
                  </div>
                </div>
                <div className="rail-copy">
                  This preview is waiting for approval. Apply it to write the exact patch, or discard it to keep the workspace unchanged.
                </div>
                <div className="pending-action-row">
                  <button
                    className="message-action-button primary"
                    type="button"
                    onClick={() => onApplyPreview(latestPendingPreview.previewId)}
                    disabled={loading || !historyLoaded}
                  >
                    Apply Preview
                  </button>
                  <button
                    className="message-action-button ghost"
                    type="button"
                    onClick={() => onDiscardPreview(latestPendingPreview.previewId)}
                    disabled={loading || !historyLoaded}
                  >
                    Discard Preview
                  </button>
                </div>
              </section>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}