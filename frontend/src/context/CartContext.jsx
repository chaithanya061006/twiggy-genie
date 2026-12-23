import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { useAuth } from './AuthContext';
import { useToast } from './ToastContext';

const CartContext = createContext(null);

export function CartProvider({ children }) {
  const { token, isAuthenticated } = useAuth();
  const toast = useToast();
  const [cart, setCart] = useState(null);
  const [loading, setLoading] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [replaceConflict, setReplaceConflict] = useState(null);

  const refreshCart = useCallback(async () => {
    if (!token || !isAuthenticated) {
      setCart(null);
      return null;
    }
    setLoading(true);
    try {
      const data = await apiRequest('/cart', { token });
      setCart(data);
      return data;
    } catch {
      return null;
    } finally {
      setLoading(false);
    }
  }, [token, isAuthenticated]);

  useEffect(() => {
    if (isAuthenticated && token) {
      refreshCart();
    } else {
      setCart(null);
      setDrawerOpen(false);
      setReplaceConflict(null);
    }
  }, [isAuthenticated, token, refreshCart]);

  const addItem = useCallback(
    async (dishId, quantity = 1, { replaceCart = false, dishName = null } = {}) => {
      if (!token) throw new Error('Please sign in to add items to your cart.');
      try {
        const updated = await apiRequest('/cart/items', {
          method: 'POST',
          token,
          body: { dish_id: dishId, quantity, replace_cart: replaceCart },
        });
        setCart(updated);
        toast.success(
          replaceCart
            ? `Cart replaced with ${quantity}× ${dishName || dishId}`
            : `Added ${quantity}× ${dishName || dishId} to cart`
        );
        return { ok: true, cart: updated };
      } catch (err) {
        if (err?.code === 'RESTAURANT_CONFLICT' && !replaceCart) {
          setReplaceConflict({
            dishId,
            quantity,
            dishName,
            currentRestaurantId: err.details?.current_restaurant_id,
            requestedRestaurantId: err.details?.requested_restaurant_id,
          });
          return { ok: false, conflict: true, error: err };
        }
        toast.error(err.message);
        return { ok: false, error: err };
      }
    },
    [token, toast]
  );

  const confirmReplaceCart = useCallback(async () => {
    if (!replaceConflict) return;
    const target = replaceConflict;
    setReplaceConflict(null);
    await addItem(target.dishId, target.quantity, {
      replaceCart: true,
      dishName: target.dishName,
    });
  }, [replaceConflict, addItem]);

  const cancelReplaceCart = useCallback(() => {
    setReplaceConflict(null);
  }, []);

  const updateItemQuantity = useCallback(
    async (dishId, quantity) => {
      if (!token) return;
      try {
        const updated = await apiRequest(`/cart/items/${encodeURIComponent(dishId)}`, {
          method: 'PATCH',
          token,
          body: { quantity },
        });
        setCart(updated);
        return updated;
      } catch (err) {
        toast.error(err.message);
        throw err;
      }
    },
    [token, toast]
  );

  const removeItem = useCallback(
    async (dishId) => {
      if (!token) return;
      try {
        const updated = await apiRequest(`/cart/items/${encodeURIComponent(dishId)}`, {
          method: 'DELETE',
          token,
        });
        setCart(updated);
        toast.info('Item removed from cart');
        return updated;
      } catch (err) {
        toast.error(err.message);
        throw err;
      }
    },
    [token, toast]
  );

  const replaceItem = useCallback(
    async (oldDishId, newDishId, quantity = null) => {
      if (!token) return;
      const body = { new_dish_id: newDishId };
      if (quantity !== null) body.quantity = quantity;
      try {
        const updated = await apiRequest(
          `/cart/items/${encodeURIComponent(oldDishId)}/replace`,
          { method: 'PUT', token, body }
        );
        setCart(updated);
        toast.success(`Replaced ${oldDishId} with ${newDishId}`);
        return updated;
      } catch (err) {
        toast.error(err.message);
        throw err;
      }
    },
    [token, toast]
  );

  const clearCart = useCallback(async () => {
    if (!token) return;
    try {
      const updated = await apiRequest('/cart', { method: 'DELETE', token });
      setCart(updated);
      toast.info('Cart cleared');
      return updated;
    } catch (err) {
      toast.error(err.message);
      throw err;
    }
  }, [token, toast]);

  const setCartBudget = useCallback(
    async (maxBudgetInr) => {
      if (!token) return null;
      try {
        const updated = await apiRequest('/cart/budget', {
          method: 'PUT',
          token,
          body: { max_budget_inr: maxBudgetInr },
        });
        setCart(updated);
        toast.success(
          maxBudgetInr
            ? `Cart budget updated to ₹${maxBudgetInr}.`
            : 'Cart budget override cleared.'
        );
        return updated;
      } catch (err) {
        toast.error(err.message);
        throw err;
      }
    },
    [token, toast]
  );

  return (
    <CartContext.Provider
      value={{
        cart,
        setCart,
        loading,
        itemCount: cart?.total_quantity || 0,
        drawerOpen,
        setDrawerOpen,
        refreshCart,
        addItem,
        updateItemQuantity,
        removeItem,
        replaceItem,
        setCartBudget,
        clearCart,
        replaceConflict,
        confirmReplaceCart,
        cancelReplaceCart,
      }}
    >
      {children}
    </CartContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useCart() {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error('useCart must be used within CartProvider');
  return ctx;
}
