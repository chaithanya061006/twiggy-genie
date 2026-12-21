export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1'
).replace(/\/+$/, '');

export const CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi',
  'Hyderabad',
  'Pune',
  'Chennai',
];

export const CUISINES = [
  'South Indian',
  'North Indian',
  'Biryani',
  'Chinese',
  'Street Food',
  'Healthy',
  'Desserts',
  'Seafood',
];

export const DIET_OPTIONS = [
  { value: 'veg', label: 'Vegetarian', short: 'Veg', badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  { value: 'jain', label: 'Jain', short: 'Jain', badgeClass: 'bg-lime-50 text-lime-800 border-lime-200' },
  { value: 'eggetarian', label: 'Eggetarian', short: 'Egg', badgeClass: 'bg-amber-50 text-amber-800 border-amber-200' },
  { value: 'nonveg', label: 'Non-vegetarian', short: 'Non-Veg', badgeClass: 'bg-rose-50 text-rose-700 border-rose-200' },
];

export const ALLERGENS = [
  { value: 'dairy', label: 'Dairy' },
  { value: 'egg', label: 'Egg' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'peanut', label: 'Peanut' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'soy', label: 'Soy' },
  { value: 'tree_nut', label: 'Tree Nut' },
];

export const ORDER_LIFECYCLE_STEPS = [
  { key: 'PLACED', label: 'Placed', timeField: 'placed_at' },
  { key: 'ACCEPTED', label: 'Accepted', timeField: 'accepted_at' },
  { key: 'PREPARING', label: 'Preparing', timeField: 'preparing_at' },
  { key: 'OUT_FOR_DELIVERY', label: 'Out for Delivery', timeField: 'out_for_delivery_at' },
  { key: 'DELIVERED', label: 'Delivered', timeField: 'delivered_at' },
];

export const CUISINE_GRADIENTS = {
  'South Indian': 'from-amber-500 via-orange-500 to-amber-600',
  'North Indian': 'from-orange-600 via-red-500 to-orange-500',
  Biryani: 'from-amber-600 via-orange-600 to-rose-600',
  Chinese: 'from-rose-500 via-red-500 to-orange-500',
  'Street Food': 'from-yellow-500 via-orange-500 to-red-500',
  Healthy: 'from-emerald-500 via-teal-500 to-emerald-600',
  Desserts: 'from-pink-500 via-rose-400 to-orange-400',
  Seafood: 'from-sky-500 via-cyan-600 to-blue-600',
};

export const CUISINE_TAGLINES = {
  'South Indian': 'Crisp dosas, idli & coastal spice',
  'North Indian': 'Rich gravies, tandoor & breads',
  Biryani: 'Fragrant rice & slow-cooked spices',
  Chinese: 'Wok-tossed noodles & bold sauces',
  'Street Food': 'Tangy chaat & quick bites',
  Healthy: 'Light bowls & wholesome greens',
  Desserts: 'Warm mithai & sweet treats',
  Seafood: 'Coastal curries & fresh catches',
};

export const SUGGESTED_PROMPTS = [
  'Find vegetarian food under ₹300',
  'Show Jain restaurants near me',
  'Find biryani without peanuts',
  'Suggest spicy food under ₹500',
  'Find restaurants delivering within 30 minutes',
  'Show my cart',
  'Track my order',
  'Suggest something nice for dinner',
];

export function formatINR(value) {
  const num = Number(value ?? 0);
  if (Number.isNaN(num)) return '₹0.00';
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: num % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function getDietMeta(diet) {
  return (
    DIET_OPTIONS.find((d) => d.value === diet) || {
      value: diet,
      label: diet || 'Any',
      short: diet || 'Any',
      badgeClass: 'bg-stone-100 text-stone-700 border-stone-200',
    }
  );
}

export function getAllergenLabel(allergen) {
  return ALLERGENS.find((a) => a.value === allergen)?.label || allergen;
}

export function getOrderStatusBadgeClass(status) {
  switch (status) {
    case 'PLACED':
      return 'bg-orange-50 text-orange-700 border-orange-200';
    case 'ACCEPTED':
      return 'bg-amber-50 text-amber-800 border-amber-200';
    case 'PREPARING':
      return 'bg-sky-50 text-sky-700 border-sky-200';
    case 'OUT_FOR_DELIVERY':
      return 'bg-indigo-50 text-indigo-700 border-indigo-200';
    case 'DELIVERED':
      return 'bg-emerald-50 text-emerald-700 border-emerald-200';
    case 'CANCELLED':
      return 'bg-rose-50 text-rose-700 border-rose-200';
    default:
      return 'bg-stone-100 text-stone-700 border-stone-200';
  }
}
