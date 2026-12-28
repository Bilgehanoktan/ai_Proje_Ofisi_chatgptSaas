export type DispatchLimits = {
  max_parallel: number;
  max_stage_tokens: number;
};

function ceiling(value: number | undefined, fallback: number, maximum: number) {
  if (value === undefined) return fallback;
  return Number.isSafeInteger(value) ? Math.min(value, maximum) : 0;
}

export function dispatchOptions(limits?: DispatchLimits) {
  // Older summary endpoints omit limits. Stay within the local host's policy.
  const parallel = ceiling(limits?.max_parallel, 3, 8);
  const tokens = ceiling(limits?.max_stage_tokens, 192, 256);
  const quotas = Array.from({length: parallel}, (_, i) => i + 1);
  const depths = [...new Set([96, 192, tokens])].filter(n => n >= 16 && n <= tokens);
  return {quotas, depths, defaultQuota: Math.min(4, parallel), defaultDepth: Math.min(192, tokens)};
}

export function directiveError(status: number, data: Record<string, unknown>) {
  const code = typeof data.detail === 'string' ? data.detail : data.reason;
  switch (code) {
    case 'COMPANY_LIMIT':
      return 'Şirket sınırı aşıldı. “Öncelik, ekip ve model” bölümünden paralel ajan sayısını veya yanıt derinliğini azaltın.';
    case 'COMPANY_CUMULATIVE_BUDGET_EXCEEDED':
    case 'PROJECT_CUMULATIVE_BUDGET_EXCEEDED':
    case 'BUDGET_LIMIT':
      return 'Görev için ayrılabilecek bütçe aşıldı.';
    case 'OPERATIONS_HALTED':
      return 'Şirket operasyonları duraklatıldı.';
    case 'CEO_BACKEND_UNREACHABLE':
      return 'Görev hizmetine ulaşılamadı.';
    case 'INVALID_CEO_DIRECTIVE':
    case 'INVALID_INSTRUCTION':
      return '1 ile 2000 karakter arasında bir görev girin.';
  }
  if (status === 401) return 'Oturumunuzu yenileyin.';
  if (status === 403) return 'Şirket bu işleme izin vermedi. Oturumunuzu ve görev yetkinizi kontrol edin.';
  // Keep existing machine-readable reasons, never reflect arbitrary server details.
  return typeof data.reason === 'string' && /^[A-Z][A-Z0-9_]{1,79}$/.test(data.reason)
    ? data.reason : `HTTP ${status}`;
}
