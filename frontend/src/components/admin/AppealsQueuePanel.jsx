import React, { useState } from 'react';
import { api } from '../../services/api';
import { formatConfidenceDisplay, isConfidenceAvailable } from '../../utils/moderationDisplay';
import { AppealDecisionModal } from './AppealDecisionModal';

export const AppealsQueuePanel = ({ appeals = [], onResolved }) => {
  const [statusFilter, setStatusFilter] = useState('PENDING');
  const [typeFilter, setTypeFilter] = useState('all');
  const [selectedAppeal, setSelectedAppeal] = useState(null);
  const [decisionPrompt, setDecisionPrompt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [serverError, setServerError] = useState('');

  const filteredAppeals = appeals.filter((row) =>
    (statusFilter === 'ALL' || row.status === statusFilter)
    && (typeFilter === 'all' || row.content_type === typeFilter),
  );

  const openDecision = (appeal, action) => {
    setServerError('');
    setDecisionPrompt({ appeal, action });
  };

  const confirmDecision = async (reason, idempotencyKey) => {
    if (!decisionPrompt) return;
    setBusy(true);
    setServerError('');
    try {
      const updated = await api.resolveAdminAppeal(
        decisionPrompt.appeal.id,
        decisionPrompt.action,
        true,
        reason,
        idempotencyKey,
      );
      setDecisionPrompt(null);
      if (selectedAppeal?.id === updated.id) {
        setSelectedAppeal(updated);
      }
      await onResolved?.();
    } catch (err) {
      setServerError(err.message || 'Could not resolve this appeal.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="card">
        <h2 className="admin-section-title">
          Moderation appeals ({filteredAppeals.length} of {appeals.length})
        </h2>
        <p className="admin-section-desc">
          Dedicated queue for user appeals. Original AI predictions and prior human rejection reasons remain separate from appeal outcomes.
        </p>

        <div className="admin-filters">
          <label className="admin-filter-label">
            Appeal status
            <select
              className="form-select compact-select"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="PENDING">Pending appeals</option>
              <option value="ACCEPTED">Accepted</option>
              <option value="REJECTED">Rejected</option>
              <option value="ALL">All appeals</option>
            </select>
          </label>
          <label className="admin-filter-label">
            Content type
            <select
              className="form-select compact-select"
              value={typeFilter}
              onChange={(event) => setTypeFilter(event.target.value)}
            >
              <option value="all">All content</option>
              <option value="post">Posts</option>
              <option value="comment">Comments</option>
            </select>
          </label>
        </div>

        {filteredAppeals.length === 0 ? (
          <p className="admin-muted" role="status">
            No appeals match the selected filter.
          </p>
        ) : (
          <div className="table-responsive" role="region" aria-label="Moderation appeals table" tabIndex={0}>
            <table className="table" aria-label="Moderation appeals">
              <caption className="sr-only">Submitted content appeals with original moderation decisions and appeal outcomes.</caption>
              <thead>
                <tr>
                  <th scope="col">Submitted</th>
                  <th scope="col">Type</th>
                  <th scope="col">Content</th>
                  <th scope="col">Original rejection reason</th>
                  <th scope="col">User appeal reason</th>
                  <th scope="col">Appeal status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredAppeals.map((appeal) => (
                  <tr key={appeal.id}>
                    <td className="admin-time-cell">
                      {appeal.submitted_at ? new Date(appeal.submitted_at).toLocaleString() : '—'}
                    </td>
                    <td>{appeal.content_type}</td>
                    <td className="admin-content-preview">{appeal.content || '—'}</td>
                    <td style={{ maxWidth: '220px' }}>
                      {appeal.original_rejection_reason ? (
                        <div className="table-reason-text">{appeal.original_rejection_reason}</div>
                      ) : (
                        <div className="table-reason-legacy">Unavailable (legacy decision)</div>
                      )}
                    </td>
                    <td style={{ maxWidth: '240px' }}>
                      {appeal.appeal_reason ? (
                        <div className="table-reason-text">{appeal.appeal_reason}</div>
                      ) : (
                        <div className="table-reason-legacy">Unavailable (legacy appeal)</div>
                      )}
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          appeal.status === 'ACCEPTED'
                            ? 'badge-normal'
                            : appeal.status === 'REJECTED'
                              ? 'badge-hate'
                              : 'badge-flagged'
                        }`}
                      >
                        {appeal.status}
                      </span>
                    </td>
                    <td>
                      <div className="admin-table-actions">
                        <button
                          type="button"
                          className="btn btn-secondary admin-table-btn"
                          onClick={() => setSelectedAppeal(appeal)}
                        >
                          Inspect
                        </button>
                        {appeal.status === 'PENDING' && (
                          <>
                            <button
                              type="button"
                              className="btn btn-success admin-table-btn"
                              onClick={() => openDecision(appeal, 'ACCEPT')}
                            >
                              Accept appeal
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger admin-table-btn"
                              onClick={() => openDecision(appeal, 'REJECT')}
                            >
                              Reject appeal
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedAppeal && (
        <div
          className="modal-overlay"
          role="dialog"
          aria-modal="true"
          aria-labelledby="appeal-inspect-title"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSelectedAppeal(null);
          }}
        >
          <section className="card modal-content" style={{ maxWidth: '680px', width: '100%' }}>
            <div className="modal-header" style={{ marginBottom: '1rem' }}>
              <h2 id="appeal-inspect-title" className="admin-section-title" style={{ margin: 0 }}>
                Appeal inspection ({selectedAppeal.content_type})
              </h2>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedAppeal(null)}>
                Close
              </button>
            </div>

            <h3 className="admin-subheading">Content &amp; automated AI prediction</h3>
            <dl className="admin-dl" style={{ marginBottom: '1rem' }}>
              <dt>Content</dt>
              <dd className="admin-content-body">{selectedAppeal.content}</dd>

              <dt>AI prediction</dt>
              <dd>{selectedAppeal.ai_prediction?.label || '—'}</dd>

              <dt>AI confidence</dt>
              <dd>
                {selectedAppeal.ai_prediction
                  ? (isConfidenceAvailable(selectedAppeal.ai_prediction)
                    ? formatConfidenceDisplay(selectedAppeal.ai_prediction, { includeLevel: true })
                    : 'Unavailable (human review required)')
                  : '—'}
              </dd>

              <dt>AI recommendation</dt>
              <dd>{selectedAppeal.moderation_recommendation || '—'}</dd>
            </dl>

            <h3 className="admin-subheading">
              {selectedAppeal.original_review_action === 'AUTOMATIC_BLOCK'
                ? 'Original automatic moderation decision'
                : 'Original human moderation decision'}
            </h3>
            <dl className="admin-dl" style={{ marginBottom: '1rem' }}>
              <dt>Original decision</dt>
              <dd>
                {selectedAppeal.original_decision || 'BLOCKED'}
                {selectedAppeal.original_reviewer_role ? ` (${selectedAppeal.original_reviewer_role})` : ''}
              </dd>

              <dt>Original rejection reason</dt>
              <dd>
                {selectedAppeal.original_rejection_reason || 'No rejection reason recorded (legacy record).'}
              </dd>

              <dt>
                {selectedAppeal.original_review_action === 'AUTOMATIC_BLOCK'
                  ? 'Original automatic decision at'
                  : 'Original reviewed at'}
              </dt>
              <dd>{selectedAppeal.original_reviewed_at ? new Date(selectedAppeal.original_reviewed_at).toLocaleString() : '—'}</dd>
            </dl>

            <h3 className="admin-subheading">User appeal &amp; resolution</h3>
            <dl className="admin-dl" style={{ marginBottom: '1rem' }}>
              <dt>Appeal status</dt>
              <dd>{selectedAppeal.status}</dd>

              <dt>Submitted at</dt>
              <dd>{selectedAppeal.submitted_at ? new Date(selectedAppeal.submitted_at).toLocaleString() : '—'}</dd>

              <dt>User appeal reason</dt>
              <dd>
                {selectedAppeal.appeal_reason
                  || 'Unavailable (submitted before appeal reason persistence).'}
              </dd>

              {selectedAppeal.resolution_reason && (
                <>
                  <dt>Appeal decision reason</dt>
                  <dd>{selectedAppeal.resolution_reason}</dd>
                </>
              )}
              {selectedAppeal.resolved_at && (
                <>
                  <dt>Resolved at</dt>
                  <dd>{new Date(selectedAppeal.resolved_at).toLocaleString()}</dd>
                </>
              )}
            </dl>

            {selectedAppeal.moderation_history?.length > 0 && (
              <>
                <h3 className="admin-subheading">Moderation history</h3>
                <ul style={{ margin: '0 0 1rem', paddingLeft: '1.15rem', color: '#36475e', fontSize: '0.84rem' }}>
                  {selectedAppeal.moderation_history.map((hist, idx) => (
                    <li key={`${hist.content_id}-${idx}`}>
                      {hist.timestamp ? new Date(hist.timestamp).toLocaleString() : 'Recorded'} · AI: {hist.ai_label || '—'} · Status: {hist.action_taken}
                      {hist.human_review?.rejection_reason ? ` · Initial reason: ${hist.human_review.rejection_reason}` : ''}
                    </li>
                  ))}
                </ul>
              </>
            )}

            {selectedAppeal.status === 'PENDING' && (
              <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-success"
                  onClick={() => openDecision(selectedAppeal, 'ACCEPT')}
                >
                  Accept appeal
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={() => openDecision(selectedAppeal, 'REJECT')}
                >
                  Reject appeal
                </button>
              </div>
            )}
          </section>
        </div>
      )}

      {decisionPrompt && (
        <AppealDecisionModal
          appeal={decisionPrompt.appeal}
          action={decisionPrompt.action}
          busy={busy}
          serverError={serverError}
          onCancel={() => {
            setDecisionPrompt(null);
            setServerError('');
          }}
          onConfirm={confirmDecision}
        />
      )}
    </>
  );
};
