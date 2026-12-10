import React, { useState } from 'react';
import { api } from '../../services/api';
import { formatConfidenceDisplay, isConfidenceAvailable } from '../../utils/moderationDisplay';
import { ContentReviewPanel } from './ContentReviewPanel';
import { RejectionReasonModal } from './RejectionReasonModal';

const CONFIRMATION_ACTIONS = new Set(['APPROVED', 'BLOCKED', 'REJECT', 'FLAG', 'FLAGGED_FOR_REVIEW']);

export const ReviewQueueTable = ({ queue, onReviewed }) => {
  const [loadingId, setLoadingId] = useState(null);
  const [inspectItem, setInspectItem] = useState(null);
  const [rejectItem, setRejectItem] = useState(null);
  const [rejectError, setRejectError] = useState('');
  const [error, setError] = useState('');
  const [typeFilter, setTypeFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');

  const handleAction = async (item, action) => {
    const apiAction = action === 'REJECT' ? 'BLOCKED' : action;
    if (apiAction === 'BLOCKED') {
      setError('');
      setRejectError('');
      setRejectItem(item);
      return;
    }

    let confirmAction = false;
    if (CONFIRMATION_ACTIONS.has(action) || apiAction === 'FLAGGED_FOR_REVIEW') {
      const actionLabel = apiAction === 'APPROVED'
        ? 'approve and publish'
        : 'flag for manual review';
      const ok = window.confirm(`Confirm ${actionLabel} for this content?`);
      if (!ok) return;
      confirmAction = true;
    }

    const itemKey = `${item.content_type}-${item.id}`;
    setLoadingId(itemKey);
    setError('');
    try {
      await api.reviewPost(item.id, action, item.content_type, confirmAction);
      if (onReviewed) onReviewed();
    } catch (err) {
      setError(err.message || 'Action failed');
    } finally {
      setLoadingId(null);
    }
  };

  const handleRejectConfirm = async (rejectionReason) => {
    if (!rejectItem) return;
    const itemKey = `${rejectItem.content_type}-${rejectItem.id}`;
    setLoadingId(itemKey);
    setRejectError('');
    setError('');
    try {
      await api.reviewPost(
        rejectItem.id,
        'REJECT',
        rejectItem.content_type,
        true,
        rejectionReason,
      );
      setRejectItem(null);
      if (onReviewed) onReviewed();
    } catch (err) {
      setRejectError(err.message || 'Rejection failed');
    } finally {
      setLoadingId(null);
    }
  };

  const filteredQueue = queue.filter((item) =>
    (typeFilter === 'all' || item.content_type === typeFilter) &&
    (statusFilter === 'all' || item.moderation_status === statusFilter)
  );

  if (queue.length === 0) {
    return (
      <div className="card admin-empty-state" role="status">
        Review queue is empty. No flagged or blocked content requires manual intervention.
      </div>
    );
  }

  return (
    <>
      <div className="card">
        <h2 className="admin-section-title">
          Manual review queue ({filteredQueue.length} of {queue.length})
        </h2>
        {error && <div className="notice-card notice-card-error" role="alert" style={{ marginBottom: '1rem' }}>{error}</div>}

        <div className="admin-filters">
          <label className="admin-filter-label">
            Content type
            <select className="form-select compact-select" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}>
              <option value="all">All content</option>
              <option value="post">Posts</option>
              <option value="comment">Comments</option>
            </select>
          </label>
          <label className="admin-filter-label">
            Moderation status
            <select className="form-select compact-select" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="all">All statuses</option>
              <option value="FLAGGED_FOR_REVIEW">Flagged for review</option>
              <option value="BLOCKED">Blocked</option>
            </select>
          </label>
        </div>

        {filteredQueue.length === 0 ? (
          <p role="status" className="admin-muted">No items match these filters.</p>
        ) : (

        <div className="table-responsive" role="region" aria-label="Review queue table" tabIndex={0}>
          <table className="table" aria-label="Moderation review queue">
            <caption className="sr-only">Posts and comments awaiting or receiving manual moderation review.</caption>
            <thead>
              <tr>
                <th scope="col">Type</th>
                <th scope="col">Content</th>
                <th scope="col">AI prediction</th>
                <th scope="col">Recommendation</th>
                <th scope="col">Status</th>
                <th scope="col">Created</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredQueue.map((item) => {
                const itemKey = `${item.content_type}-${item.id}`;
                return <tr key={itemKey}>
                  <td>{item.content_type}</td>
                  <td className="admin-content-preview">
                    {item.content}
                  </td>
                  <td>
                    <span
                      className={`status-text-${(item.ai_prediction?.label || 'unknown').toLowerCase().replace(/\s+/g, '-')}`}
                    >
                      {item.ai_prediction?.label || 'Unknown'}
                      {item.ai_prediction && ` (${isConfidenceAvailable(item.ai_prediction) ? formatConfidenceDisplay(item.ai_prediction) : 'Confidence unavailable'})`}
                    </span>
                  </td>
                  <td>{item.moderation_recommendation || '—'}</td>
                  <td>
                    <span className="badge badge-flagged" aria-label={`Status ${item.moderation_status}`}>
                      {item.moderation_status}
                    </span>
                  </td>
                  <td className="admin-time-cell">{item.created_at ? new Date(item.created_at).toLocaleString() : '—'}</td>
                  <td>
                    <div className="admin-table-actions">
                      <button
                        type="button"
                        className="btn btn-secondary admin-table-btn"
                        onClick={() => setInspectItem({ id: item.id, content_type: item.content_type })}
                      >
                        Inspect
                      </button>
                      <button
                        type="button"
                        className="btn btn-success admin-table-btn"
                        onClick={() => handleAction(item, 'APPROVED')}
                        disabled={loadingId === itemKey}
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger admin-table-btn"
                        onClick={() => handleAction(item, 'REJECT')}
                        disabled={loadingId === itemKey}
                      >
                        Reject
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary admin-table-btn"
                        onClick={() => handleAction(item, 'FLAG')}
                        disabled={loadingId === itemKey}
                      >
                        Flag
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary admin-table-btn"
                        onClick={() => handleAction(item, 'MARK_REVIEWED')}
                        disabled={loadingId === itemKey}
                      >
                        Mark reviewed
                      </button>
                    </div>
                  </td>
                </tr>;
              })}
            </tbody>
          </table>
        </div>
        )}
      </div>

      {inspectItem && (
        <ContentReviewPanel
          itemId={inspectItem.id}
          contentType={inspectItem.content_type}
          onClose={() => setInspectItem(null)}
          onReviewed={() => {
            setInspectItem(null);
            if (onReviewed) onReviewed();
          }}
        />
      )}

      {rejectItem && (
        <RejectionReasonModal
          item={rejectItem}
          busy={loadingId === `${rejectItem.content_type}-${rejectItem.id}`}
          serverError={rejectError}
          onCancel={() => {
            setRejectItem(null);
            setRejectError('');
          }}
          onConfirm={handleRejectConfirm}
        />
      )}
    </>
  );
};
