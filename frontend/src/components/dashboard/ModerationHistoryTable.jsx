import React from 'react';
import {
  formatHistoryConfidence,
  formatHumanDecisionAction,
  getUserModerationSummary,
} from '../../utils/moderationDisplay';

const statusBadgeClass = (status) => {
  if (status === 'APPROVED') return 'badge badge-normal';
  if (status === 'BLOCKED') return 'badge badge-hate';
  return 'badge badge-flagged';
};

export const ModerationHistoryTable = ({ history }) => {
  if (!history.length) {
    return null;
  }

  return (
    <div className="table-responsive" role="region" aria-label="My moderation history table" tabIndex={0}>
      <table className="table" aria-label="My moderation history">
        <caption className="sr-only">Your moderation predictions, confidence, recommendations, and final statuses.</caption>
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Type</th>
            <th scope="col">AI category</th>
            <th scope="col">AI confidence</th>
            <th scope="col">AI recommendation</th>
            <th scope="col">Final status</th>
            <th scope="col">Human decision &amp; reason</th>
          </tr>
        </thead>
        <tbody>
          {history.map((entry, idx) => {
            const summary = getUserModerationSummary({
              moderation_status: entry.action_taken,
              decision_source: entry.decision_source,
              automated_decision: entry.automated_decision,
              appeal_requested_at: entry.appeal_requested_at,
              appeal_status: entry.appeal_status,
              appeal_resolution: entry.appeal_resolution,
              human_review: entry.human_review,
            });
            const hasHumanReview = Boolean(entry.human_review?.reviewed || entry.human_review?.reviewed_at);
            const hasAutomaticDecision = Boolean(
              entry.decision_source === 'AUTOMATIC' || entry.automated_decision,
            );
            return (
              <tr key={`${entry.content_type}-${entry.content_id}-${entry.timestamp}-${idx}`}>
                <td className="admin-time-cell">
                  {entry.timestamp ? new Date(entry.timestamp).toLocaleString() : '—'}
                </td>
                <td>{entry.content_type}</td>
                <td>{entry.ai_label}</td>
                <td>{formatHistoryConfidence(entry)}</td>
                <td>{entry.recommendation || '—'}</td>
                <td>
                  <span className={statusBadgeClass(entry.action_taken)} aria-label={`Status ${entry.action_taken}`}>
                    {entry.action_taken}
                  </span>
                </td>
                <td style={{ maxWidth: '300px' }}>
                  {(hasHumanReview || hasAutomaticDecision) ? (
                    <>
                      <div className="human-decision-heading" style={{ fontSize: '0.8rem' }}>
                        {summary.appealPending
                          ? `Prior: ${hasHumanReview ? formatHumanDecisionAction(entry.human_review) : 'Automatically blocked by AI moderation'} · Appeal pending`
                          : summary.appealResolutionReason || entry.appeal_status === 'ACCEPTED' || entry.appeal_status === 'REJECTED'
                            ? summary.statusLabel
                            : hasHumanReview
                              ? formatHumanDecisionAction(entry.human_review)
                              : summary.statusLabel}
                      </div>
                      {summary.originalRejectionReason && (
                        <div className="table-reason-text">
                          <strong>Initial reason:</strong> {summary.originalRejectionReason}
                        </div>
                      )}
                      {summary.isLegacyWithoutReason && summary.status === 'BLOCKED' && (
                        <div className="table-reason-legacy">{summary.detail}</div>
                      )}
                      {summary.appealResolutionReason && (
                        <div className="table-reason-text">
                          <strong>Appeal decision:</strong> {summary.appealResolutionReason}
                        </div>
                      )}
                      {entry.human_review?.reviewed_at && (
                        <div className="admin-time-cell">
                          Reviewed {new Date(entry.human_review.reviewed_at).toLocaleString()}
                        </div>
                      )}
                      {!entry.human_review?.reviewed_at && entry.automated_decision?.decided_at && (
                        <div className="admin-time-cell">
                          Decided automatically {new Date(entry.automated_decision.decided_at).toLocaleString()}
                        </div>
                      )}
                      {summary.appealResolvedAt && (
                        <div className="admin-time-cell">
                          Appeal resolved {new Date(summary.appealResolvedAt).toLocaleString()}
                        </div>
                      )}
                    </>
                  ) : summary.status === 'BLOCKED' ? (
                    <div className="table-reason-legacy">{summary.detail}</div>
                  ) : (
                    '—'
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
