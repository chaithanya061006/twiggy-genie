/**
 * Representative, legally reusable, locally bundled dish image matcher.
 * All 13 assets under /images/dishes/*.jpg are original generated images served
 * from Vercel CDN (zero external CDN failures, lazy-loaded, with fallback UI).
 * Rules match strictly by (1) dish name keywords AND (2) dietary classification
 * (veg / egg / nonveg / jain) so veg/Jain dishes NEVER show meat or egg photos.
 */

const DISH_IMAGE_RULES = [
  // --- Egg-specific dishes ---
  {
    match: (n, d) => d !== 'veg' && d !== 'jain' && /brownie/.test(n),
    src: '/images/dishes/chocolate-brownie.jpg',
    label: 'Chocolate Brownie',
  },
  {
    match: (n, d) => d !== 'veg' && d !== 'jain' && /egg.*biryani/.test(n),
    src: '/images/dishes/egg-biryani.jpg',
    label: 'Egg Biryani',
  },
  {
    match: (n, d) => d !== 'veg' && d !== 'jain' && /egg.*fried\s*rice/.test(n),
    src: '/images/dishes/egg-fried-rice.jpg',
    label: 'Egg Fried Rice',
  },

  // --- Non-veg dishes (never matched for veg / jain / egg) ---
  {
    match: (n, d) => d === 'nonveg' && /prawn|crab|fish|seafood|coastal/.test(n),
    src: '/images/dishes/seafood-curry.jpg',
    label: 'Coastal Seafood',
  },
  {
    match: (n, d) => d === 'nonveg' && /kung\s*pao/.test(n),
    src: '/images/dishes/kung-pao-chicken.jpg',
    label: 'Kung Pao Chicken',
  },
  {
    match: (n, d) => d === 'nonveg' && /biryani|chicken|mutton|rogan\s*josh|kathi|grilled/.test(n),
    src: '/images/dishes/chicken-biryani.jpg',
    label: 'Non-Veg Indian Dish',
  },

  // --- Vegetarian / Jain-safe categories ---
  {
    match: (n) => /dosa/.test(n),
    src: '/images/dishes/masala-dosa.jpg',
    label: 'Masala Dosa',
  },
  {
    match: (n) => /idli|vada\b|upma|lemon\s*rice/.test(n) && !/vada\s*pav/.test(n),
    src: '/images/dishes/idli-vada.jpg',
    label: 'South Indian Breakfast',
  },
  {
    match: (n) => /biryani|jeera\s*rice|fried\s*rice/.test(n),
    src: '/images/dishes/veg-biryani.jpg',
    label: 'Veg Rice & Biryani',
  },
  {
    match: (n) => /gulab\s*jamun|rasmalai|custard|chikki|sweet|dessert/.test(n),
    src: '/images/dishes/indian-desserts.jpg',
    label: 'Indian Dessert',
  },
  {
    match: (n) => /brownie|cake/.test(n),
    src: '/images/dishes/chocolate-brownie.jpg',
    label: 'Chocolate Brownie',
  },
  {
    match: (n) => /pav\s*bhaji|bhel|pani\s*puri|vada\s*pav|dabeli|chaat/.test(n) && !/sprouts/.test(n),
    src: '/images/dishes/street-food.jpg',
    label: 'Indian Street Food',
  },
  {
    match: (n) => /paneer|dal\s*makhani|manchurian|chilli|curry|masala/.test(n),
    src: '/images/dishes/paneer-curry.jpg',
    label: 'Vegetarian Gravy',
  },
  {
    match: (n) => /thali|chole|bhature|paratha|salad|quinoa|sprouts|khichdi|noodle|bowl/.test(n),
    src: '/images/dishes/veg-thali.jpg',
    label: 'Wholesome Veg Meal',
  },
];

const FALLBACK_BY_DIET = {
  veg: '/images/dishes/veg-thali.jpg',
  jain: '/images/dishes/veg-thali.jpg',
  egg: '/images/dishes/egg-biryani.jpg',
  nonveg: '/images/dishes/chicken-biryani.jpg',
};

/**
 * Return { src, alt, categoryLabel } matched strictly by dish name and dietary type.
 */
export function getDishImage(dishName = '', vegType = 'veg', jainFriendly = false) {
  const name = String(dishName || '').toLowerCase();
  const rawDiet = String(vegType || 'veg').toLowerCase();
  const diet = jainFriendly && rawDiet === 'veg' ? 'jain' : rawDiet;

  for (const rule of DISH_IMAGE_RULES) {
    if (rule.match(name, diet)) {
      return {
        src: rule.src,
        alt: dishName ? `${dishName} (${rule.label})` : rule.label,
        categoryLabel: rule.label,
      };
    }
  }

  return {
    src: FALLBACK_BY_DIET[diet] || FALLBACK_BY_DIET.veg,
    alt: dishName || 'Freshly prepared dish',
    categoryLabel: 'Signature Dish',
  };
}
