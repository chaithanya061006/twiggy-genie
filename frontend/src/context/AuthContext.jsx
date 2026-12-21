import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest, setUnauthorizedHandler } from '../api/client';
import { useToast } from './ToastContext';

const TOKEN_STORAGE_KEY = 'twiggy_genie_jwt';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const toast = useToast();
  const [token, setToken] = useState(() => {
    try {
      return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
    } catch {
      return null;
    }
  });
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(token));

  const persistToken = useCallback((nextToken) => {
    setToken(nextToken);
    try {
      if (nextToken) {
        window.sessionStorage.setItem(TOKEN_STORAGE_KEY, nextToken);
      } else {
        window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    } catch {
      // sessionStorage may be blocked in strict private modes
    }
  }, []);

  const logout = useCallback(
    (reason = null) => {
      persistToken(null);
      setUser(null);
      if (reason) {
        toast.info(reason);
      }
    },
    [persistToken, toast]
  );

  useEffect(() => {
    setUnauthorizedHandler((msg) => {
      logout(msg || 'Your session expired. Please sign in again.');
    });
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const refreshMe = useCallback(
    async (activeToken = token) => {
      if (!activeToken) {
        setUser(null);
        setLoading(false);
        return null;
      }
      setLoading(true);
      try {
        const me = await apiRequest('/auth/me', {
          token: activeToken,
          suppressAuthRedirect: true,
        });
        setUser(me);
        return me;
      } catch (err) {
        if (err?.status === 401) {
          persistToken(null);
          setUser(null);
        }
        return null;
      } finally {
        setLoading(false);
      }
    },
    [token, persistToken]
  );

  useEffect(() => {
    if (token) {
      refreshMe(token);
    } else {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const login = useCallback(
    async (email, password) => {
      const data = await apiRequest('/auth/login', {
        method: 'POST',
        body: { email, password },
        suppressAuthRedirect: true,
      });
      persistToken(data.access_token);
      setUser(data.user);
      return data.user;
    },
    [persistToken]
  );

  const register = useCallback(
    async (payload) => {
      const data = await apiRequest('/auth/register', {
        method: 'POST',
        body: payload,
        suppressAuthRedirect: true,
      });
      persistToken(data.access_token);
      setUser(data.user);
      return data.user;
    },
    [persistToken]
  );

  const updateProfile = useCallback(
    async (payload) => {
      const updated = await apiRequest('/profile', {
        method: 'PUT',
        body: payload,
        token,
      });
      setUser((prev) => (prev ? { ...prev, profile: updated } : prev));
      return updated;
    },
    [token]
  );

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        profile: user?.profile || null,
        isAuthenticated: Boolean(token && user),
        loading,
        login,
        register,
        logout,
        refreshMe,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
