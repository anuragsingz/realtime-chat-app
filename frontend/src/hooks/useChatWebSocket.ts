import { useCallback, useEffect, useRef, useState } from "react";
import { tokens, WS_BASE_URL } from "../services/api";
import type { WsEnvelope } from "../types/chat";

export type WsStatus = "connecting" | "connected" | "disconnected";

export function useChatWebSocket(
  enabled: boolean,
  onEvent: (envelope: WsEnvelope) => void
) {
  const [status, setStatus] = useState<WsStatus>("disconnected");
  const wsRef = useRef<WebSocket | null>(null);
  const handlerRef = useRef(onEvent);
  const retriesRef = useRef(0);
  const closedByUserRef = useRef(false);

  handlerRef.current = onEvent;

  useEffect(() => {
    if (!enabled) {
      wsRef.current?.close();
      wsRef.current = null;
      setStatus("disconnected");
      return;
    }

    closedByUserRef.current = false;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;

    const connect = () => {
      const token = tokens.getAccess();
      if (!token || closedByUserRef.current) return;

      setStatus("connecting");
      const socket = new WebSocket(`${WS_BASE_URL}/ws?token=${encodeURIComponent(token)}`);
      wsRef.current = socket;

      socket.onopen = () => {
        setStatus("connected");
        retriesRef.current = 0;
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ event: "ping", data: {} }));
          }
        }, 25000);
      };

      socket.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data) as WsEnvelope;
          if (parsed.event !== "pong") {
            handlerRef.current(parsed);
          }
        } catch {
          // ignore malformed frames
        }
      };

      socket.onclose = () => {
        window.clearInterval(pingTimer);
        setStatus("disconnected");
        if (!closedByUserRef.current) {
          const delay = Math.min(15000, 1000 * 2 ** retriesRef.current);
          retriesRef.current += 1;
          reconnectTimer = window.setTimeout(connect, delay);
        }
      };

      socket.onerror = () => {
        socket.close();
      };
    };

    connect();

    const onTokenRefresh = () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
    window.addEventListener("pulsechat:token-refreshed", onTokenRefresh);

    return () => {
      closedByUserRef.current = true;
      window.clearTimeout(reconnectTimer);
      window.clearInterval(pingTimer);
      window.removeEventListener("pulsechat:token-refreshed", onTokenRefresh);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [enabled]);

  const send = useCallback((event: string, data: Record<string, unknown>) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event, data }));
      return true;
    }
    return false;
  }, []);

  return { status, send };
}
