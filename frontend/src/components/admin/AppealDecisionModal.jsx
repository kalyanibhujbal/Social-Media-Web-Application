import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, ShieldAlert, X } from 'lucide-react';
import { createIdempotencyKey } from '../posts/composerHelpers';

export const AppealDecisionModal = ({
  appeal,
  action,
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
  const isAccept = action === 'ACCEPT';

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

  if (!appeal) return null;

  const trimmed = reason.trim();
  const displayError = validationError || serverError;

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy || submittingRef.current) return;
    if (trimmed.length < 5) {
      setValidationError('Enter a clear decision reason of at least 5 characters.');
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
        style={{ maxWidth: '560px', width: '100%' }}
        role="dialog"
        aria-modal="true"
        aria-labelledby="appeal-decision-title"
        aria-describedby="appeal-decision-desc"
      >
        <header className="modal-header">
          <div>
            <span className="eyebrow">APPEAL RESOLUTION</span>
            <h2 id="appeal-decision-title" className="modal-title">
              {isAccept ? <CheckCircle2 size={19} aria-hidden="true" /> : <ShieldAlert size={19} aria-hidden="true" />}
              {' '}
              {isAccept ? `Accept appeal & publish ${appeal.content_type}` : `Reject appeal & keep ${appeal.content_type} blocked`}
            </h2>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close appeal decision dialog"
          >
            <X size={18} />
          </button>
        </header>

        <p id="appeal-decision-desc" className="admin-section-desc">
          {isAccept
            ? 'Accepting this appeal publishes the content and preserves the original AI prediction and prior rejection record.'
            : 'Rejecting this appeal keeps the content blocked and prevents repeated appeals on this same blocking decision.'}
        </p>

        {appeal.appeal_reason && (
          <div className="admin-soft-panel" style={{ fontStyle: 'normal', marginBottom: '0.85rem' }}>
            <div className="admin-metric-label" style={{ marginBottom: '0.25rem' }}>
              Submitted appeal reason
            </div>
            <div className="admin-content-body">{appeal.appeal_reason}</div>
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-group">
            <label htmlFor="appeal-decision-reason-input" className="form-label">
              Appeal decision reason <span aria-hidden="true">*</span>
            </label>
            <textarea
              ref={textareaRef}
              id="appeal-decision-reason-input"
              className="form-textarea"
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                idempotencyKeyRef.current = createIdempotencyKey();
                if (validationError && event.target.value.trim().length >= 5) {
                  setValidationError('');
                }
              }}
              placeholder={
                isAccept
                  ? 'Explain why the appeal is granted (e.g., Quoted discussion does not promote harm).'
                  : 'Explain why the original block stands (e.g., Content remains targeted harassment).'
              }
              required
              disabled={busy}
            />
            <div className="admin-confidence-meta" style={{ marginTop: '0.35rem', marginBottom: 0 }}>
              <span className="muted-note">Required (5 to 500 characters). Shared with the content author.</span>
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
            <button
              type="submit"
              className={`btn ${isAccept ? 'btn-success' : 'btn-danger'}`}
              disabled={busy || trimmed.length < 5}
            >
              {busy
                ? 'Saving decision…'
                : isAccept
                  ? 'Confirm accept appeal'
                  : 'Confirm reject appeal'}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
};
