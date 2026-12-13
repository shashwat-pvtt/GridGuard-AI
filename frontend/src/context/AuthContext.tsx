import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  clearStoredSession,
  extractApiErrorMessage,
  getMe,
  getStoredToken,
  getStoredUsername,
  loginAdmin,
  logoutAdmin,
  setStoredSession,
  setUnauthorizedHandler,
} from "../services/api";
import type { AdminUser } from "../types/api";

interface AuthContextValue {
  user: AdminUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AdminUser | null>(() => {
    const token = getStoredToken();
    const username = getStoredUsername();
    if (token && username) {
      return { username, role: "admin", authenticated: true };
    }
    return null;
  });
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(getStoredToken()));

  const handleSessionInvalidated = useCallback(() => {
    clearStoredSession();
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleSessionInvalidated);
  }, [handleSessionInvalidated]);

  const refreshUser = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setIsLoading(false);
      return;
    }
    try {
      const me = await getMe();
      setUser(me);
    } catch {
      clearStoredSession();
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = useCallback(async (username: string, password: string) => {
    try {
      const res = await loginAdmin(username, password);
      setStoredSession(res.access_token, res.username);
      setUser({
        username: res.username,
        role: "admin",
        authenticated: true,
      });
    } catch (err) {
      throw new Error(extractApiErrorMessage(err, "Authentication failed."));
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutAdmin();
    } catch {
      // Clear local session regardless of server revocation response
      clearStoredSession();
    } finally {
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: Boolean(user),
        isLoading,
        login,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider.");
  }
  return ctx;
}
