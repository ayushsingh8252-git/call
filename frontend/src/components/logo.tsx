/** A handset lifted off its line. */
export const Logo = ({ size = 22 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden className="shrink-0">
    <rect width="24" height="24" rx="6.5" fill="var(--color-ink)" />
    <path d="M6.2 11.6c2.9-4.6 8.7-4.6 11.6 0l-2.5 1.5-1.5-1.9a4.6 4.6 0 0 0-3.6 0l-1.5 1.9z" fill="#fff" />
    <path d="M7 17.2h10" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);
