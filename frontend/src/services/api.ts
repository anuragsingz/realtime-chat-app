import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import type { TokenPairResponse } from "../types/chat";

export const API_BASE_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const WS_BASE_URL = (
  import.meta.env.VITE_WS_URL ||
  API_BASE_URL.replace(/^http/, "ws")
).replace(/\/$/, "");

const ACCESS_KEY = "pc_access_token";
const REFRESH_KEY = "pc_refresh_token";

export const tokens = {
  getAccess: () => localStorage.getItem(ACCESS_KEY),
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  set: (access: string, refresh: string) => {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear: () => {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

export const api = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 20000,
});

api.interceptors.request.use((config) => {
  const token = tokens.getAccess();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshingPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const rt = tokens.getRefresh();
  if (!rt) return null;
  try {
    const { data } = await axios.post<TokenPairResponse>(`${API_BASE_URL}/api/v1/auth/refresh`, {
      refresh_token: rt,
    });
    tokens.set(data.access_token, data.refresh_token);
    window.dispatchEvent(new CustomEvent("pulsechat:token-refreshed", { detail: data.access_token }));
    return data.access_token;
  } catch {
    tokens.clear();
    window.dispatchEvent(new CustomEvent("pulsechat:unauthorized"));
    return null;
  }
}

api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    if (
      error.response?.status === 401 &&
      original &&
      !original._retry &&
      !original.url?.includes("/auth/login") &&
      !original.url?.includes("/auth/register") &&
      !original.url?.includes("/auth/refresh")
    ) {
      original._retry = true;
      if (!refreshingPromise) {
        refreshingPromise = refreshAccessToken().finally(() => {
          refreshingPromise = null;
        });
      }
      const newAccess = await refreshingPromise;
      if (newAccess) {
        original.headers.Authorization = `Bearer ${newAccess}`;
        return api(original);
      }
    }
    return Promise.reject(error);
  }
);

export function getErrorMessage(err: unknown, fallback = "Something went wrong."): string {
  const e = err as { response?: { data?: { error?: { message?: string }; detail?: string } }; message?: string };
  return e?.response?.data?.error?.message || e?.response?.data?.detail || e?.message || fallback;
}
