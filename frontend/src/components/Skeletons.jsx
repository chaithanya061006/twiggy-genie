export function RestaurantCardSkeleton() {
  return (
    <div className="overflow-hidden rounded-2xl border border-stone-200 bg-white">
      <div className="skeleton h-32 w-full" />
      <div className="space-y-2.5 p-4">
        <div className="skeleton h-4 w-2/3 rounded" />
        <div className="skeleton h-3 w-1/2 rounded" />
        <div className="mt-3 flex justify-between border-t border-stone-100 pt-3">
          <div className="skeleton h-3 w-24 rounded" />
          <div className="skeleton h-4 w-14 rounded-full" />
        </div>
      </div>
    </div>
  );
}

export function DishCardSkeleton() {
  return (
    <div className="space-y-3 rounded-2xl border border-stone-200 bg-white p-4">
      <div className="flex justify-between">
        <div className="skeleton h-5 w-20 rounded-full" />
        <div className="skeleton h-4 w-10 rounded" />
      </div>
      <div className="skeleton h-4 w-3/4 rounded" />
      <div className="skeleton h-4 w-1/3 rounded" />
      <div className="skeleton h-5 w-1/2 rounded-full" />
      <div className="skeleton h-9 w-full rounded-xl" />
    </div>
  );
}
