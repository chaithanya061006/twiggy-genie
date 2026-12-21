import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { BrandLogo } from '../components/BrandLogo';
import { DishCard } from '../components/DishCard';
import { RestaurantCard } from '../components/RestaurantCard';
import { OrderStepper } from '../components/OrderStepper';

describe('Twiggy Genie UI Components', () => {
  it('renders original Twiggy Genie branding', () => {
    render(<BrandLogo showTagline />);
    expect(screen.getByText('Twiggy')).toBeInTheDocument();
    expect(screen.getByText('Genie')).toBeInTheDocument();
    expect(screen.getByText('AI Food Concierge')).toBeInTheDocument();
  });

  it('disables ordering on closed restaurants', () => {
    render(
      <MemoryRouter>
        <RestaurantCard
          restaurant={{
            id: 'R013',
            name: 'Spice Junction 13',
            city: 'Bengaluru',
            cuisine: 'Street Food',
            rating: 4.1,
            open_hours: '10:00-23:00',
            is_open: false,
            price_band: 2,
          }}
        />
      </MemoryRouter>
    );
    expect(screen.getByText('CLOSED')).toBeInTheDocument();
    expect(screen.getByText(/ordering disabled/i)).toBeInTheDocument();
  });

  it('displays exact dish ID, allergens, spice 0-5, and locks add button when closed', () => {
    render(
      <DishCard
        dish={{
          id: 'D0003',
          restaurant_id: 'R001',
          name: 'Rava Upma',
          veg_type: 'veg',
          jain_friendly: true,
          spice_level: 0,
          allergens: ['gluten', 'tree_nut'],
          price: 343,
          prep_minutes: 10,
          rating: 4.6,
          can_order: false,
        }}
        restaurantOpen={false}
        onAdd={vi.fn()}
      />
    );
    expect(screen.getByText('D0003')).toBeInTheDocument();
    expect(screen.getByText('Jain')).toBeInTheDocument();
    expect(screen.getByText('Contains Gluten')).toBeInTheDocument();
    expect(screen.getByText('Contains Tree Nut')).toBeInTheDocument();
    expect(screen.getByText('(0/5)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Restaurant Closed/i })).toBeDisabled();
  });

  it('renders simulated lifecycle stepper states and cancelled banner', () => {
    const { rerender } = render(<OrderStepper status="PREPARING" timeline={{}} />);
    expect(screen.getByText('PREPARING')).toBeInTheDocument();
    expect(screen.getByText('Out for Delivery')).toBeInTheDocument();

    rerender(<OrderStepper status="CANCELLED" timeline={{ cancelled_at: '2026-12-21T10:00:00Z' }} />);
    expect(screen.getByText(/Order Cancelled/i)).toBeInTheDocument();
  });
});
