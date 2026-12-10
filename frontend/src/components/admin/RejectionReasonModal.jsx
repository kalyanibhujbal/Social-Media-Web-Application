import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, ShieldAlert, X } from 'lucide-react';

export const RejectionReasonModal = ({ item, busy = false, serverError = '', onCancel, onConfirm }) => {
  const [reason, setReason] = useState('');
  const [validationError, setValidationError] = useState('');
  const dialogRef = useRef(null);
  const textareaRef = useRef(null);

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

  const handleSubmit = (event) => {
    event.preventDefault();
    if (busy) return;
    if (trimmed.length < 5) {
      setValidationError('Enter a clear rejection reason of at least 5 characters.');
      textareaRef.current?.focus();
      return;
    }
    setValidationError('');
    onConfirm?.(trimmed);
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
        aria-labelledby="rejection-reason-title"
        aria-describedby="rejection-reason-desc"
      >
        <header className="modal-header">
          <div>
            <span className="eyebrow">MODERATION DECISION</span>
            <h2 id="rejection-reason-title" className="modal-title">
              <ShieldAlert size={19} aria-hidden="true" /> Reject &amp; block {item.content_type || 'content'}
            </h2>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close rejection dialog"
          >
            <X size={18} />
          </button>
        </header>

        <p id="rejection-reason-desc" className="admin-section-desc">
          A clear rejection reason is required. Rejected content stays unpublished and the reason will be shown to the content author.
        </p>

        {item.content && (
          <div className="admin-soft-panel" style={{ fontStyle: 'normal', marginBottom: '1rem' }}>
            <div className="admin-metric-label" style={{ marginBottom: '0.25rem' }}>
              Submitted {item.content_type || 'content'}
              {item.ai_prediction?.label ? ` · Automated AI label: ${item.ai_prediction.label}` : ''}
            </div>
            <div className="admin-content-body">
              {item.content.length > 220 ? `${item.content.slice(0, 220)}…` : item.content}
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-group">
            <label htmlFor="rejection-reason-input" className="form-label">
              Rejection reason <span aria-hidden="true">*</span>
            </label>
            <textarea
              ref={textareaRef}
              id="rejection-reason-input"
              className="form-textarea"
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                if (validationError && event.target.value.trim().length >= 5) {
                  setValidationError('');
                }
              }}
              placeholder="Explain the policy issue clearly (e.g., Contains targeted religious hate speech violating community guidelines)."
              required
              disabled={busy}
            />
            <div className="admin-confidence-meta" style={{ marginTop: '0.35rem', marginBottom: 0 }}>
              <span className="muted-note">Minimum 5 characters. Stored separately from AI predictions.</span>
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
            <button type="submit" className="btn btn-danger" disabled={busy || trimmed.length < 5}>
              {busy ? 'Rejecting…' : 'Confirm rejection'}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
};
