import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../services/api';
import { formatConfidenceDisplay } from '../../utils/moderationDisplay';
import { RejectionReasonModal } from './RejectionReasonModal';

const CONFIRMATION_ACTIONS = new Set(['APPROVED', 'FLAG', 'FLAGGED_FOR_REVIEW']);

export const ContentReviewPanel = ({ itemId, contentType, onClose, onReviewed }) => {
  const [post, setPost] = useState(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectError, setRejectError] = useState('');
  const [error, setError] = useState('');
  const dialogRef = useRef(null);

  useEffect(() => {
    const previousFocus = document.activeElement;
    const firstButton = dialogRef.current?.querySelector('button:not(:disabled)');
    (firstButton || dialogRef.current)?.focus();
    return () => previousFocus?.focus?.();
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const data = await api.getAdminContent(itemId, contentType);
        if (!cancelled) setPost(data);
      } catch (err) {
        if (!cancelled) setError(err.message || 'Failed to load content');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [itemId, contentType]);

  const runAction = async (action) => {
    const normalized = action === 'REJECT' ? 'BLOCKED' : action;
    if (normalized === 'BLOCKED') {
      setRejectError('');
      setShowRejectModal(true);
      return;
    }

    let confirmAction = false;
    if (CONFIRMATION_ACTIONS.has(action) || CONFIRMATION_ACTIONS.has(normalized)) {
      const actionLabel = normalized === 'APPROVED'
        ? 'approve and publish'
        : 'flag for manual review';
      const ok = window.confirm(`Confirm ${actionLabel} for this content?`);
      if (!ok) return;
      confirmAction = true;
    }

    setActionLoading(true);
    setError('');
    try {
      await api.reviewPost(itemId, action, contentType, confirmAction);
      if (onReviewed) onReviewed();
      if (onClose) onClose();
    } catch (err) {
      setError(err.message || 'Action failed');
    } finally {
      setActionLoading(false);
    }
  };

  const confirmReject = async (reason) => {
    setActionLoading(true);
    setRejectError('');
    try {
      await api.reviewPost(itemId, 'BLOCKED', contentType, true, reason);
      setShowRejectModal(false);
      if (onReviewed) onReviewed();
      if (onClose) onClose();
    } catch (err) {
      setRejectError(err.message || 'Rejection failed');
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="content-review-title"
      aria-describedby="content-review-summary"
      onClick={(e) => e.target === e.currentTarget && onClose?.()}
      onKeyDown={(e) => {
        if (e.key === 'Escape') onClose?.();
        if (e.key === 'Tab') {
          const focusable = e.currentTarget.querySelectorAll('button:not(:disabled), textarea, input, [tabindex="0"]');
          if (!focusable.length) return;
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }}
    >
      <div ref={dialogRef} tabIndex={-1} className="card modal-content" style={{ maxWidth: '640px', width: '100%', margin: '2rem auto' }}>
        <div className="modal-header" style={{ marginBottom: '1rem' }}>
          <h2 id="content-review-title" className="admin-section-title" style={{ margin: 0 }}>
            Content review
          </h2>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label="Close review panel">
            Close
          </button>
        </div>

        <p id="content-review-summary" className="sr-only">Inspect the selected {contentType} and record a moderation decision.</p>

        {loading && <p className="admin-muted">Loading content…</p>}
        {error && <div className="notice-card notice-card-error" role="alert" style={{ marginBottom: '1rem' }}>{error}</div>}

        {post && (
          <div>
            <h3 className="admin-subheading">Submitted content &amp; automated AI prediction</h3>
            <dl className="admin-dl" style={{ marginBottom: '1.1rem' }}>
              <dt>Content type</dt>
              <dd>{contentType}</dd>

              <dt>Content</dt>
              <dd className="admin-content-body">{post.content}</dd>

              <dt>AI prediction</dt>
              <dd>{post.ai_prediction?.label || '—'}</dd>

              <dt>AI confidence</dt>
              <dd>
                {formatConfidenceDisplay(post.ai_prediction, { includeLevel: true })}
              </dd>

              <dt>AI recommendation</dt>
              <dd>{post.moderation_recommendation || '—'}</dd>

              <dt>AI rule indicators</dt>
              <dd>
                {post.ai_prediction?.explanation ? (
                  <>
                    <span>{post.ai_prediction.explanation.method || 'Model attribution'}</span>
                    {post.ai_prediction.explanation.top_words?.length > 0 && (
                      <ul style={{ margin: '0.35rem 0 0', paddingLeft: '1.1rem' }}>
                        {post.ai_prediction.explanation.top_words.map((item, index) => (
                          <li key={`${item.word}-${index}`}>{item.word}: {item.matched_rule || 'Keyword rule'}</li>
                        ))}
                      </ul>
                    )}
                  </>
                ) : '—'}
              </dd>

              <dt>Submitted</dt>
              <dd>{new Date(post.created_at).toLocaleString()}</dd>

              <dt>Inference time</dt>
              <dd>{post.ai_prediction?.inference_timestamp ? new Date(post.ai_prediction.inference_timestamp).toLocaleString() : '—'}</dd>

              <dt>Model version</dt>
              <dd>
                {post.ai_prediction?.model_name || '—'} v{post.ai_prediction?.model_version || '—'}
              </dd>
            </dl>

            <h3 className="admin-subheading">Moderation decision &amp; routing</h3>
            <dl className="admin-dl">
              <dt>Final status</dt>
              <dd>{post.moderation_status}</dd>

              <dt>Decision source</dt>
              <dd>{post.decision_source || (post.human_decision ? 'HUMAN' : 'HUMAN_REQUIRED')}</dd>

              <dt>Human decision</dt>
              <dd>
                {post.human_decision
                  ? `${post.human_decision.decision || post.human_decision.review_action || post.moderation_status}${post.human_decision.reviewer_role ? ` (${post.human_decision.reviewer_role})` : ''}`
                  : (post.admin_reviewed ? 'Reviewed (legacy record)' : 'Awaiting human review')}
              </dd>

              <dt>Reviewed at</dt>
              <dd>{post.human_decision?.reviewed_at ? new Date(post.human_decision.reviewed_at).toLocaleString() : '—'}</dd>

              <dt>Rejection reason</dt>
              <dd>
                {post.rejection_reason || post.human_decision?.rejection_reason || post.automated_decision?.reason
                  || (post.moderation_status === 'BLOCKED' ? 'No rejection reason recorded (legacy record).' : '—')}
              </dd>

              <dt>Status message</dt>
              <dd>{post.moderation_explanation || '—'}</dd>
            </dl>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '1.25rem' }}>
              <button type="button" className="btn btn-success" disabled={actionLoading} onClick={() => runAction('APPROVED')}>
                Approve
              </button>
              <button type="button" className="btn btn-danger" disabled={actionLoading} onClick={() => runAction('REJECT')}>
                Reject
              </button>
              <button type="button" className="btn btn-secondary" disabled={actionLoading} onClick={() => runAction('FLAG')}>
                Flag
              </button>
              <button type="button" className="btn btn-secondary" disabled={actionLoading} onClick={() => runAction('MARK_REVIEWED')}>
                Mark reviewed
              </button>
            </div>
          </div>
        )}
      </div>
      {showRejectModal && post && (
        <RejectionReasonModal
          item={{ id: itemId, content_type: contentType, content: post.content, ai_prediction: post.ai_prediction }}
          busy={actionLoading}
          serverError={rejectError}
          onCancel={() => {
            setShowRejectModal(false);
            setRejectError('');
          }}
          onConfirm={confirmReject}
        />
      )}
    </div>
  );
};
