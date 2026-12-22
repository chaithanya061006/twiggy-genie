import { useState } from 'react';
import { UtensilsCrossed } from 'lucide-react';
import { getDishImage } from '../utils/dishImages';

/**
 * Lazy-loaded, diet-aware dish image with graceful fallback UI on error.
 */
export function DishImage({
  name,
  vegType = 'veg',
  jainFriendly = false,
  className = 'h-36 w-full',
  roundedClass = 'rounded-xl',
  showBadge = false,
}) {
  const [failed, setFailed] = useState(false);
  const { src, alt } = getDishImage(name, vegType, jainFriendly);

  const fallbackBg =
    vegType === 'nonveg'
      ? 'from-rose-50 to-orange-100 text-rose-500'
      : vegType === 'egg'
        ? 'from-amber-50 to-yellow-100 text-amber-600'
        : 'from-emerald-50 to-lime-100 text-emerald-600';

  return (
    <div className={`relative overflow-hidden bg-stone-100 ${roundedClass} ${className}`}>
      {!failed ? (
        <img
          src={src}
          alt={alt}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
          className="h-full w-full object-cover transition duration-300 group-hover:scale-105"
        />
      ) : (
        <div
          role="img"
          aria-label={alt}
          className={`flex h-full w-full items-center justify-center bg-gradient-to-br ${fallbackBg}`}
        >
          <UtensilsCrossed className="h-7 w-7 opacity-80" />
        </div>
      )}
      {showBadge && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute top-2 left-2 rounded-md bg-white/90 px-1.5 py-0.5 text-[10px] font-bold shadow-xs backdrop-blur-xs"
        >
          <span
            className={
              vegType === 'nonveg'
                ? 'text-rose-700'
                : vegType === 'egg'
                  ? 'text-amber-700'
                  : 'text-emerald-700'
            }
          >
            {vegType === 'nonveg' ? 'NON-VEG' : vegType === 'egg' ? 'EGG' : jainFriendly ? 'JAIN' : 'VEG'}
          </span>
        </span>
      )}
    </div>
  );
}
