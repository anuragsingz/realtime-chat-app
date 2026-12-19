import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { tokens } from "../services/api";
import { chatApi } from "../services/chatApi";
import type { UserProfile } from "../types/chat";

interface AuthCtx {
  user: UserProfile | null;
  loading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (username: string, email: string, display_name: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: UserProfile) => void;
}

const AuthContext = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const init = async () => {
      if (!tokens.getAccess() && !tokens.getRefresh()) {
        setLoading(false);
        return;
      }
      try {
        const profile = await chatApi.me();
        setUser(profile);
      } catch {
        tokens.clear();
        setUser(null);
      } finally {
        setLoading(false);
      }
    };
    init();

    const onUnauth = () => setUser(null);
    window.addEventListener("pulsechat:unauthorized", onUnauth);
    return () => window.removeEventListener("pulsechat:unauthorized", onUnauth);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await chatApi.login({ email, password });
    tokens.set(res.access_token, res.refresh_token);
    setUser(res.user);
  }, []);

  const register = useCallback(
    async (username: string, email: string, display_name: string, password: string) => {
      const res = await chatApi.register({ username, email, display_name, password });
      tokens.set(res.access_token, res.refresh_token);
      setUser(res.user);
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      await chatApi.logout(tokens.getRefresh());
    } catch {
      // Clear local session regardless
    } finally {
      tokens.clear();
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{ user, loading, isAuthenticated: Boolean(user), login, register, logout, setUser }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be inside AuthProvider");
  return ctx;
}
