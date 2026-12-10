import React from 'react';
import { formatHistoryConfidence } from '../../utils/moderationDisplay';

export const PendingReviewList = ({ items }) => {
  if (!items.length) {
    return (
      <p className="admin-muted" role="status">
        No items pending manual review.
      </p>
    );
  }

  return (
    <ul className="pending-review-list" aria-label="Items pending review" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
      {items.map((item) => (
        <li key={`${item.type}-${item.id}`} className="card" style={{ padding: '1rem', marginBottom: '0.75rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
            <span className="badge badge-flagged" aria-label={`Type: ${item.type}`}>
              {item.type === 'post' ? 'Post' : 'Comment'}
            </span>
            <span className="admin-muted">
              {item.prediction_label} · {formatHistoryConfidence({ ai_label: item.prediction_label, confidence: item.confidence })}
            </span>
          </div>
          <p className="pending-review-preview">{item.content_preview}</p>
          <p className="pending-review-status">
            Status: <strong>{item.moderation_status}</strong>
          </p>
        </li>
      ))}
    </ul>
  );
};
