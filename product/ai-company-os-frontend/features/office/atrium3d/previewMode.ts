export type OfficePreviewMode = 'atrium3d' | 'atelier' | null;

export type OfficePreviewPolicy = {
  readonly readOnly: boolean;
  readonly allowLiveApi: boolean;
  readonly allowMutations: boolean;
  readonly syntheticData: boolean;
  readonly badgeLabel: string;
};

export const OFFICE_PREVIEW_POLICIES: Readonly<Record<'atrium3d' | 'atelier', OfficePreviewPolicy>> = Object.freeze({
  atrium3d: Object.freeze({
    readOnly: true,
    allowLiveApi: false,
    allowMutations: false,
    syntheticData: true,
    badgeLabel: 'SENTETİK ÖNİZLEME · SALT OKUNUR · CANLI API KAPALI',
  }),
  atelier: Object.freeze({
    readOnly: true,
    allowLiveApi: false,
    allowMutations: false,
    syntheticData: true,
    badgeLabel: 'ATELIER · ÖRNEK · SALT OKUNUR',
  }),
});

export function parseOfficePreviewMode(raw: string | string[] | null | undefined): OfficePreviewMode {
  const first = Array.isArray(raw) ? raw[0] : raw;
  if (typeof first !== 'string') return null;
  const normalized = first.trim().toLowerCase();
  if (normalized === 'atrium3d') return 'atrium3d';
  if (normalized === 'atelier') return 'atelier';
  return null;
}

export function isSyntheticAtriumPreview(mode: OfficePreviewMode | undefined): boolean {
  return mode === 'atrium3d';
}
