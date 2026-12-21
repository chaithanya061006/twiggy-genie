import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { OrderConfirmationModal } from '../components/OrderConfirmationModal';

const basePreview = {
  confirmation_id: 'tok_test',
  restaurant_id: 'R001',
  restaurant_name: 'Chaat Hub 1',
  items: [
    { dish_id: 'D0001', name: 'Mysore Masala Dosa', quantity: 7, line_total_inr: '2401.00' },
  ],
  pricing: {
    subtotal_inr: '2401.00',
    delivery_fee_inr: '0.00',
    gst_inr: '0.00',
    total_inr: '2401.00',
  },
  delivery_address: '12 MG Road',
  delivery_city: 'Bengaluru',
  eta_minutes: 28,
  requires_high_value_reconfirm: true,
};

describe('OrderConfirmationModal (Two-Stage Human Consent)', () => {
  it('renders normal order confirmation with single Confirm Order action', async () => {
    const user = userEvent.setup();
    const onConfirmInitial = vi.fn();
    render(
      <OrderConfirmationModal
        open
        stage="initial"
        preview={{
          ...basePreview,
          requires_high_value_reconfirm: false,
          pricing: { ...basePreview.pricing, total_inr: '343.00' },
        }}
        onClose={vi.fn()}
        onConfirmInitial={onConfirmInitial}
        onApproveHighValueAndPlace={vi.fn()}
      />
    );

    expect(screen.getByText('Confirm Your Order')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Confirm Order/i }));
    expect(onConfirmInitial).toHaveBeenCalledTimes(1);
  });

  it('requires separate Step 1 and Step 2 approval clicks for orders > ₹2,000', async () => {
    const user = userEvent.setup();
    const onConfirmInitial = vi.fn();
    const onApproveHighValue = vi.fn();

    const { rerender } = render(
      <OrderConfirmationModal
        open
        stage="initial"
        preview={basePreview}
        onClose={vi.fn()}
        onConfirmInitial={onConfirmInitial}
        onApproveHighValueAndPlace={onApproveHighValue}
      />
    );

    expect(screen.getByText(/Step 1 of 2/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Continue to High-Value Approval/i }));
    expect(onConfirmInitial).toHaveBeenCalledTimes(1);
    expect(onApproveHighValue).not.toHaveBeenCalled();

    rerender(
      <OrderConfirmationModal
        open
        stage="high_value"
        preview={basePreview}
        onClose={vi.fn()}
        onConfirmInitial={onConfirmInitial}
        onApproveHighValueAndPlace={onApproveHighValue}
      />
    );

    expect(screen.getByText(/Step 2 of 2/i)).toBeInTheDocument();
    expect(screen.getAllByText(/2,401/).length).toBeGreaterThanOrEqual(2);
    await user.click(screen.getByRole('button', { name: /Approve & Place/i }));
    expect(onApproveHighValue).toHaveBeenCalledTimes(1);
  });
});
