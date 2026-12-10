import React, { useState } from 'react';
import { api } from '../../services/api';
import { ModerationBadge } from '../moderation/ModerationBadge';
import { AppealSubmissionModal } from '../moderation/AppealSubmissionModal';
import { ExplanationModal } from '../moderation/ExplanationModal';
import { formatConfidenceDisplay, getUserModerationSummary } from '../../utils/moderationDisplay';

export const UserCommentList = ({ comments, onCommentUpdated }) => {
  const [appealTarget, setAppealTarget] = useState(null);
  const [appealBusy, setAppealBusy] = useState(false);
  const [appealError, setAppealError] = useState('');
  const [appealSuccess, setAppealSuccess] = useState('');
  const [inspectComment, setInspectComment] = useState(null);

  if (!comments.length) {
    return (
      <p className="admin-muted" role="status">
        You have not submitted any comments yet.
      </p>
    );
  }

  const handleSubmitAppeal = async (reasonText, idempotencyKey) => {
    if (!appealTarget || appealBusy) return;
    setAppealBusy(true);
    setAppealError('');
    setAppealSuccess('');
    try {
      const updated = await api.appealComment(appealTarget.id, reasonText, idempotencyKey);
      setAppealTarget(null);
      setAppealSuccess('Your comment appeal has been submitted and is pending human review.');
      await onCommentUpdated?.(updated);
    } catch (err) {
      setAppealError(err.message || 'Could not submit comment appeal.');
    } finally {
      setAppealBusy(false);
    }
  };

  return (
    <>
      {appealSuccess && (
        <div className="notice-card notice-card-success" role="status" style={{ marginBottom: '0.85rem' }}>
          {appealSuccess}
        </div>
      )}
      <div className="table-responsive" role="region" aria-label="My comments table" tabIndex={0}>
        <table className="table" aria-label="My comments moderation status">
          <caption className="sr-only">Your comments and their moderation classifications, appeal statuses, and actions.</caption>
          <thead>
            <tr>
              <th scope="col">Comment</th>
              <th scope="col">AI prediction</th>
              <th scope="col">AI confidence</th>
              <th scope="col">Status</th>
              <th scope="col">Decision &amp; appeal</th>
              <th scope="col">Submitted</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {comments.map((comment) => {
              const summary = getUserModerationSummary(comment);
              return (
                <tr key={comment.id}>
                  <td style={{ maxWidth: '240px' }}>{comment.content}</td>
                  <td>{comment.ai_prediction?.label || '—'}</td>
                  <td>
                    {formatConfidenceDisplay(comment.ai_prediction, { languageSupported: comment.language_supported })}
                  </td>
                  <td>
                    <ModerationBadge prediction={comment.ai_prediction} status={comment.moderation_status} />
                  </td>
                  <td style={{ maxWidth: '300px' }}>
                    <div className="human-decision-heading" style={{ fontSize: '0.8rem' }}>
                      {summary.statusLabel}
                    </div>
                    {summary.originalRejectionReason && (
                      <div className="table-reason-text">
                        <strong>{summary.stateKey === 'REJECTED' ? 'Rejection reason:' : 'Original rejection reason:'}</strong>{' '}
                        {summary.originalRejectionReason}
                      </div>
                    )}
                    {summary.detail && (
                      <div className={summary.isLegacyWithoutReason ? 'table-reason-legacy' : 'human-decision-meta'}>
                        {summary.detail}
                      </div>
                    )}
                    {summary.appealReason && (
                      <div className="human-decision-meta">
                        <strong>Appeal reason:</strong> {summary.appealReason}
                      </div>
                    )}
                    {summary.appealResolutionReason && (
                      <div className="table-reason-text">
                        <strong>Appeal decision reason:</strong> {summary.appealResolutionReason}
                      </div>
                    )}
                    {summary.appealSubmittedAt && (
                      <div className="admin-time-cell">
                        Appealed {new Date(summary.appealSubmittedAt).toLocaleString()}
                      </div>
                    )}
                    {summary.appealResolvedAt && (
                      <div className="admin-time-cell">
                        Resolved {new Date(summary.appealResolvedAt).toLocaleString()}
                      </div>
                    )}
                  </td>
                  <td className="admin-time-cell">
                    {new Date(comment.created_at).toLocaleString()}
                  </td>
                  <td>
                    <div className="admin-table-actions">
                      <button
                        type="button"
                        className="btn btn-quiet btn-sm"
                        onClick={() => setInspectComment(comment)}
                      >
                        View review details
                      </button>
                      {summary.canSubmitAppeal && (
                        <button
                          type="button"
                          className="btn btn-outline btn-sm"
                          onClick={() => {
                            setAppealError('');
                            setAppealSuccess('');
                            setAppealTarget(comment);
                          }}
                        >
                          Submit appeal
                        </button>
                      )}
                      {summary.appealPending && (
                        <span className="status-pill status-review" role="status">
                          Appeal pending
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {appealTarget && (
        <AppealSubmissionModal
          item={appealTarget}
          contentType="comment"
          busy={appealBusy}
          serverError={appealError}
          onCancel={() => {
            setAppealTarget(null);
            setAppealError('');
          }}
          onConfirm={handleSubmitAppeal}
        />
      )}

      {inspectComment && (
        <ExplanationModal post={inspectComment} onClose={() => setInspectComment(null)} />
      )}
    </>
  );
};
