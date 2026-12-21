/** Original Twiggy Genie brand emblem: warm saffron bowl/cloche + AI spark. */
export function BrandLogo({ size = 'md', showTagline = false }) {
  const iconSize = size === 'lg' ? 'h-10 w-10' : size === 'sm' ? 'h-7 w-7' : 'h-8 w-8';
  const textSize = size === 'lg' ? 'text-xl' : size === 'sm' ? 'text-base' : 'text-lg';

  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <span
        className={`${iconSize} inline-flex shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-orange-600 text-white shadow-sm shadow-orange-500/30`}
        aria-hidden="true"
      >
        <svg viewBox="0 0 32 32" fill="none" className="h-5 w-5" xmlns="http://www.w3.org/2000/svg">
          {/* Serving cloche dome */}
          <path
            d="M6 21C6 15.477 10.477 11 16 11C21.523 11 26 15.477 26 21H6Z"
            fill="currentColor"
            fillOpacity="0.95"
          />
          {/* Tray base */}
          <rect x="4" y="22.5" width="24" height="2.6" rx="1.3" fill="currentColor" />
          {/* AI genie spark rising above cloche */}
          <path
            d="M16 3L17.3 6.2L20.5 7.5L17.3 8.8L16 12L14.7 8.8L11.5 7.5L14.7 6.2L16 3Z"
            fill="#FEF3C7"
          />
        </svg>
      </span>
      <span className="flex flex-col leading-none">
        <span className={`${textSize} font-extrabold tracking-tight text-stone-900`}>
          Twiggy <span className="text-orange-600">Genie</span>
        </span>
        {showTagline && (
          <span className="mt-0.5 text-[11px] font-medium text-stone-500">
            AI Food Concierge
          </span>
        )}
      </span>
    </span>
  );
}
