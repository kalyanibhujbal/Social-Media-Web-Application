import React from 'react';
import { ModerationBadge } from '../moderation/ModerationBadge';
import { formatConfidenceDisplay, getUserModerationSummary } from '../../utils/moderationDisplay';

export const UserCommentList = ({ comments }) => {
  if (!comments.length) {
    return (
      <p className="admin-muted" role="status">
        You have not submitted any comments yet.
      </p>
    );
  }

  return (
    <div className="table-responsive" role="region" aria-label="My comments table" tabIndex={0}>
      <table className="table" aria-label="My comments moderation status">
        <caption className="sr-only">Your comments and their moderation classifications and statuses.</caption>
        <thead>
          <tr>
            <th scope="col">Comment</th>
            <th scope="col">AI prediction</th>
            <th scope="col">AI confidence</th>
            <th scope="col">Status</th>
            <th scope="col">Decision &amp; reason</th>
            <th scope="col">Submitted</th>
          </tr>
        </thead>
        <tbody>
          {comments.map((comment) => {
            const summary = getUserModerationSummary(comment);
            return (
              <tr key={comment.id}>
                <td style={{ maxWidth: '280px' }}>{comment.content}</td>
                <td>{comment.ai_prediction?.label || '—'}</td>
                <td>
                  {formatConfidenceDisplay(comment.ai_prediction, { languageSupported: comment.language_supported })}
                </td>
                <td>
                  <ModerationBadge prediction={comment.ai_prediction} status={comment.moderation_status} />
                </td>
                <td style={{ maxWidth: '280px' }}>
                  <div className="human-decision-heading" style={{ fontSize: '0.8rem' }}>
                    {summary.statusLabel}
                  </div>
                  {summary.status === 'BLOCKED' ? (
                    summary.rejectionReason ? (
                      <div className="table-reason-text">{summary.rejectionReason}</div>
                    ) : (
                      <div className="table-reason-legacy">{summary.detail}</div>
                    )
                  ) : (
                    <div className="human-decision-meta">{summary.detail}</div>
                  )}
                </td>
                <td className="admin-time-cell">
                  {new Date(comment.created_at).toLocaleString()}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
