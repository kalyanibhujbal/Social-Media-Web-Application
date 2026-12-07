import React from 'react';
import { formatHistoryConfidence } from '../../utils/moderationDisplay';

export const AdminModerationHistory = ({ history }) => {
  if (!history.length) {
    return <p className="admin-muted" role="status">No moderation history recorded yet.</p>;
  }

  return (
    <div className="table-responsive" role="region" aria-label="System moderation history table" tabIndex={0}>
      <table className="table" aria-label="System moderation history">
        <caption className="sr-only">Moderation classifications, decisions, and human review timestamps.</caption>
        <thead>
          <tr>
            <th scope="col">Timestamp</th>
            <th scope="col">Content type</th>
            <th scope="col">Content ID</th>
            <th scope="col">AI label</th>
            <th scope="col">Confidence</th>
            <th scope="col">Action</th>
            <th scope="col">Human review</th>
          </tr>
        </thead>
        <tbody>
          {history.map((row, idx) => (
            <tr key={`${row.content_type}-${row.content_id}-${row.timestamp}-${idx}`}>
              <td className="admin-time-cell">
                {row.timestamp ? new Date(row.timestamp).toLocaleString() : '—'}
              </td>
              <td>{row.content_type || 'post'}</td>
              <td className="admin-mono">{row.content_id?.slice(0, 8)}…</td>
              <td>{row.ai_label}</td>
              <td>{formatHistoryConfidence(row)}</td>
              <td>{row.action_taken}</td>
              <td>
                {row.human_review?.review_action || '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
