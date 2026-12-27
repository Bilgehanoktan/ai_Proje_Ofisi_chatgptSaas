"use client";

const SKIN_TONES = ['#f5d0b5', '#e8b896', '#d49b76', '#b87a56', '#8d5538'];
const HAIR_TONES = ['#1e293b', '#3b1f0e', '#6b3a19', '#854d0e', '#64748b', '#334155'];

/** Stylized role-aware SVG portrait for the 267-Agent Catalog cards. */
export default function AgentAvatarBadge({
  role,
  departmentSlug,
  colorToken,
  seed,
}: {
  role: string;
  departmentSlug: string;
  colorToken: string;
  seed: number;
}) {
  const low = `${role} ${departmentSlug}`.toLowerCase();
  const isCeo = low.includes('ceo') || low.includes('orch');
  const isEng = low.includes('eng') || low.includes('arch') || low.includes('dev') || low.includes('spatial') || low.includes('game');
  const isQa = low.includes('qa') || low.includes('sec') || low.includes('test') || low.includes('legal') || low.includes('comp');
  const isDesign = low.includes('design') || low.includes('ui') || low.includes('ux') || low.includes('brand') || low.includes('creative');
  const isFinance = low.includes('fin') || low.includes('sale') || low.includes('ops') || low.includes('pm');

  const skin = SKIN_TONES[Math.abs(seed) % SKIN_TONES.length];
  const hair = HAIR_TONES[Math.abs(seed * 3 + 1) % HAIR_TONES.length];
  const accent = colorToken || '#38bdf8';

  return (
    <svg
      width="42"
      height="42"
      viewBox="0 0 42 42"
      aria-hidden="true"
      style={{
        flex: 'none',
        borderRadius: '11px',
        background: `linear-gradient(145deg, ${accent}33, rgba(15,23,42,0.92))`,
        border: `1px solid ${accent}66`,
      }}
    >
      {/* Shoulders & tailored jacket */}
      <path d="M7 42 C8 31, 14 28, 21 28 C28 28, 34 31, 35 42 Z" fill={accent} />
      <path d="M17 28 L21 35 L25 28 Z" fill="#f8fafc" />
      {(isCeo || isFinance) && <path d="M20 31 L21 39 L22 31 Z" fill={isCeo ? '#facc15' : '#1e3a8a'} />}

      {/* Neck & Head */}
      <rect x="18.5" y="24" width="5" height="5" rx="2" fill={skin} />
      <circle cx="21" cy="18" r="8.2" fill={skin} />

      {/* Hair */}
      <path d="M12.5 17 C12.5 10.5, 29.5 10.5, 29.5 17 C27 13.5, 15 13.5, 12.5 17 Z" fill={hair} />

      {/* Role-specific signature accessory */}
      {isCeo && <ellipse cx="21" cy="7.5" rx="7.5" ry="2.2" fill="none" stroke="#facc15" strokeWidth="1.8" />}
      {isDesign && (
        <>
          <path d="M12 18 C12 9.5, 30 9.5, 30 18" fill="none" stroke={accent} strokeWidth="2" />
          <rect x="10.2" y="15.5" width="3" height="6" rx="1.5" fill={accent} />
          <rect x="28.8" y="15.5" width="3" height="6" rx="1.5" fill={accent} />
        </>
      )}
      {isEng ? (
        <rect x="14.5" y="15.5" width="13" height="4" rx="2" fill="#38bdf8" opacity="0.92" />
      ) : isQa ? (
        <rect x="14.5" y="15.5" width="13" height="4" rx="2" fill="#10b981" opacity="0.92" />
      ) : (
        <>
          <circle cx="18" cy="18" r="1.2" fill="#0f172a" />
          <circle cx="24" cy="18" r="1.2" fill="#0f172a" />
          <circle cx="18.4" cy="17.6" r="0.4" fill="#ffffff" />
          <circle cx="24.4" cy="17.6" r="0.4" fill="#ffffff" />
          <path d="M18.5 21.6 Q21 23.2 23.5 21.6" fill="none" stroke="#7c2d12" strokeWidth="1" strokeLinecap="round" opacity="0.65" />
        </>
      )}
    </svg>
  );
}
