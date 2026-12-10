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
            <th scope="col">Final status</th>
            <th scope="col">Human decision</th>
            <th scope="col">Rejection reason</th>
            <th scope="col">Appeal outcome &amp; reason</th>
          </tr>
        </thead>
        <tbody>
          {history.map((row, idx) => {
            const hr = row.human_review;
            const ad = row.automated_decision;
            const ar = row.appeal_resolution;
            const appealStatus = row.appeal_status || ar?.decision || null;
            const isAppealedPending = (
              appealStatus === 'PENDING'
              || (row.action_taken === 'FLAGGED_FOR_REVIEW' && Boolean(row.appeal_requested_at || hr?.decision === 'BLOCKED'))
            );
            const decisionLabel = hr
              ? `${hr.decision || hr.review_action || 'Reviewed'}${hr.reviewer_role ? ` (${hr.reviewer_role})` : ''}`
              : row.decision_source === 'AUTOMATIC' || ad
                ? `${ad?.decision || row.action_taken || 'AUTOMATIC'} (AUTOMATIC)`
                : 'Pending human review';
            const decisionText = isAppealedPending && (hr || ad)
              ? `Prior: ${hr ? decisionLabel : `${ad?.decision || 'BLOCKED'} (AUTOMATIC)`} · Appealed for re-review`
              : decisionLabel;
            const reasonText = hr?.rejection_reason
              || ad?.reason
              || (row.action_taken === 'BLOCKED' ? 'No rejection reason recorded (legacy)' : '—');
            const appealText = ar
              ? `${ar.decision}${ar.resolution_reason ? `: ${ar.resolution_reason}` : ''}`
              : isAppealedPending
                ? 'Appeal pending human review'
                : '—';
            return (
              <tr key={`${row.content_type}-${row.content_id}-${row.timestamp}-${idx}`}>
                <td className="admin-time-cell">
                  {row.timestamp ? new Date(row.timestamp).toLocaleString() : '—'}
                </td>
                <td>{row.content_type || 'post'}</td>
                <td className="admin-mono">{row.content_id?.slice(0, 8)}…</td>
                <td>{row.ai_label}</td>
                <td>{formatHistoryConfidence(row)}</td>
                <td>{row.action_taken}</td>
                <td>{decisionText}</td>
                <td className="privacy-request-details">{reasonText}</td>
                <td className="privacy-request-details">{appealText}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
