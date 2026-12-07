import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, ShieldAlert, X } from 'lucide-react';
import { createIdempotencyKey } from '../posts/composerHelpers';

export const AppealSubmissionModal = ({
  item,
  contentType = 'post',
  busy = false,
  serverError = '',
  onCancel,
  onConfirm,
}) => {
  const [reason, setReason] = useState('');
  const [validationError, setValidationError] = useState('');
  const dialogRef = useRef(null);
  const textareaRef = useRef(null);
  const submittingRef = useRef(false);
  const idempotencyKeyRef = useRef(createIdempotencyKey());

  useEffect(() => {
    const previousFocus = document.activeElement;
    textareaRef.current?.focus();
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !busy) {
        onCancel?.();
      }
      if (event.key === 'Tab' && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll(
          'button:not(:disabled), textarea:not(:disabled), input:not(:disabled), [tabindex="0"]',
        );
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      previousFocus?.focus?.();
    };
  }, [busy, onCancel]);

  if (!item) return null;

  const trimmed = reason.trim();
  const displayError = validationError || serverError;
  const originalReason = item.rejection_reason || item.human_decision?.rejection_reason;

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy || submittingRef.current) return;
    if (trimmed.length < 5) {
      setValidationError('Enter a clear appeal reason of at least 5 characters.');
      textareaRef.current?.focus();
      return;
    }
    setValidationError('');
    submittingRef.current = true;
    try {
      await onConfirm?.(trimmed, idempotencyKeyRef.current);
    } finally {
      submittingRef.current = false;
    }
  };

  return (
    <div
      className="modal-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onCancel?.();
      }}
    >
      <section
        ref={dialogRef}
        tabIndex={-1}
        className="card modal-content"
        style={{ maxWidth: '540px', width: '100%' }}
        role="dialog"
        aria-modal="true"
        aria-labelledby="appeal-submission-title"
        aria-describedby="appeal-submission-desc"
      >
        <header className="modal-header">
          <div>
            <span className="eyebrow">MODERATION APPEAL</span>
            <h2 id="appeal-submission-title" className="modal-title">
              <ShieldAlert size={19} aria-hidden="true" /> Appeal rejected {contentType}
            </h2>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close appeal dialog"
          >
            <X size={18} />
          </button>
        </header>

        <p id="appeal-submission-desc" className="admin-section-desc">
          Explain why this moderation decision should be reconsidered. Your {contentType} remains blocked and unpublished until a human moderator accepts your appeal.
        </p>

        {item.content && (
          <div className="admin-soft-panel" style={{ fontStyle: 'normal', marginBottom: '0.85rem' }}>
            <div className="admin-metric-label" style={{ marginBottom: '0.25rem' }}>
              Submitted {contentType}
            </div>
            <div className="admin-content-body">
              {item.content.length > 220 ? `${item.content.slice(0, 220)}…` : item.content}
            </div>
          </div>
        )}

        {originalReason && (
          <div className="rejection-reason-box" style={{ marginBottom: '1rem' }}>
            <strong>Moderator rejection reason:</strong> {originalReason}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-group">
            <label htmlFor="appeal-reason-input" className="form-label">
              Appeal reason <span aria-hidden="true">*</span>
            </label>
            <textarea
              ref={textareaRef}
              id="appeal-reason-input"
              className="form-textarea"
              rows={4}
              maxLength={500}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                idempotencyKeyRef.current = createIdempotencyKey();
                if (validationError && event.target.value.trim().length >= 5) {
                  setValidationError('');
                }
              }}
              placeholder="Provide context showing why this content complies with community standards (5 to 500 characters)."
              required
              disabled={busy}
            />
            <div className="admin-confidence-meta" style={{ marginTop: '0.35rem', marginBottom: 0 }}>
              <span className="muted-note">Minimum 5 characters. One appeal is permitted per blocking decision.</span>
              <span className="muted-note">{trimmed.length} / 500</span>
            </div>
          </div>

          {displayError && (
            <div className="notice-card notice-card-error" role="alert" style={{ marginBottom: '1rem' }}>
              <AlertCircle size={16} aria-hidden="true" /> {displayError}
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem', flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={busy || trimmed.length < 5}>
              {busy ? 'Submitting…' : 'Submit appeal'}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
};
