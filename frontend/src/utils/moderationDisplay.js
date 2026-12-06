export const isConfidenceAvailable = (prediction, languageSupported = true) => {
  if (languageSupported === false) return false;
  if (!prediction) return false;
  if (prediction.confidence_available === false) return false;
  if (prediction.is_fallback) return false;
  if (
    prediction.prediction_source === 'unsupported_language'
    || prediction.prediction_source === 'heuristic_fallback'
  ) {
    return false;
  }
  return typeof prediction.confidence === 'number' && Number.isFinite(prediction.confidence);
};

export const formatConfidenceDisplay = (
  prediction,
  { languageSupported = true, includeLevel = false } = {},
) => {
  if (!prediction) return '—';
  if (!isConfidenceAvailable(prediction, languageSupported)) {
    return languageSupported === false || prediction.prediction_source === 'unsupported_language'
      ? 'Unavailable (unsupported language)'
      : 'Unavailable';
  }
  const base = `${Math.round(Math.max(0, Math.min(1, prediction.confidence)) * 100)}%`;
  return includeLevel && prediction.confidence_level
    ? `${base} · ${prediction.confidence_level.toLowerCase()}`
    : base;
};

export const formatHistoryConfidence = (row) => {
  if (!row || row.confidence == null) return '—';
  if (row.ai_label === 'Uncertain' && Number(row.confidence) === 0) {
    return 'Unavailable';
  }
  return `${Math.round(Number(row.confidence) * 100)}%`;
};
