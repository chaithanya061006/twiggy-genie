import { describe, expect, it } from 'vitest';
import { getDishImage } from '../utils/dishImages';

describe('dishImages matcher', () => {
  it('matches dishes accurately by name and dietary type', () => {
    expect(getDishImage('Mysore Masala Dosa (Regular)', 'veg', false).src).toBe('/images/dishes/masala-dosa.jpg');
    expect(getDishImage('Idli Sambar (Combo)', 'veg', true).src).toBe('/images/dishes/idli-vada.jpg');
    expect(getDishImage('Veg Dum Biryani', 'veg', false).src).toBe('/images/dishes/veg-biryani.jpg');
    expect(getDishImage('Egg Biryani', 'egg', false).src).toBe('/images/dishes/egg-biryani.jpg');
    expect(getDishImage('Hyderabadi Chicken Biryani', 'nonveg', false).src).toBe('/images/dishes/chicken-biryani.jpg');
    expect(getDishImage('Prawn Curry', 'nonveg', false).src).toBe('/images/dishes/seafood-curry.jpg');
    expect(getDishImage('Kung Pao Chicken', 'nonveg', false).src).toBe('/images/dishes/kung-pao-chicken.jpg');
    expect(getDishImage('Egg Fried Rice', 'egg', false).src).toBe('/images/dishes/egg-fried-rice.jpg');
    expect(getDishImage('Pav Bhaji', 'veg', false).src).toBe('/images/dishes/street-food.jpg');
    expect(getDishImage('Gulab Jamun', 'veg', false).src).toBe('/images/dishes/indian-desserts.jpg');
    expect(getDishImage('Chocolate Brownie', 'egg', false).src).toBe('/images/dishes/chocolate-brownie.jpg');
    expect(getDishImage('Paneer Butter Masala', 'veg', false).src).toBe('/images/dishes/paneer-curry.jpg');
    expect(getDishImage('Veg Thali', 'veg', true).src).toBe('/images/dishes/veg-thali.jpg');
  });

  it('never serves meat, seafood, or egg photos for veg or jain dishes', () => {
    const nonVegFiles = new Set([
      '/images/dishes/chicken-biryani.jpg',
      '/images/dishes/seafood-curry.jpg',
      '/images/dishes/kung-pao-chicken.jpg',
      '/images/dishes/egg-biryani.jpg',
      '/images/dishes/egg-fried-rice.jpg',
    ]);
    for (const sample of ['Masala Dosa', 'Veg Biryani', 'Paneer Curry', 'Sprouts Chaat', 'Mystery Special']) {
      expect(nonVegFiles.has(getDishImage(sample, 'veg', false).src)).toBe(false);
      expect(nonVegFiles.has(getDishImage(sample, 'jain', true).src)).toBe(false);
    }
  });
});
