import { useEffect, useRef, useState } from 'react';
import type { McpActivityItem } from '../services/api';

interface UseDataiWebSocketOptions {
  enabled?: boolean;
  onDashboardUpdated?: () => void;
  onMcpActivity?: (activity: McpActivityItem) => void;
}

export function useDataiWebSocket({
  enabled = true,
  onDashboardUpdated,
  onMcpActivity,
}: UseDataiWebSocketOptions) {
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const callbacksRef = useRef({ onDashboardUpdated, onMcpActivity });
  callbacksRef.current = { onDashboardUpdated, onMcpActivity };

  useEffect(() => {
    if (!enabled) {
      setConnected(false);
      return;
    }
    let cancelled = false;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;

    const connect = () => {
      if (cancelled) return;
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsUrl = `${protocol}//${window.location.host}/ws`;

      try {
        const ws = new WebSocket(wsUrl);
        wsRef.current = ws;

        ws.onopen = () => {
          if (!cancelled) {
            setConnected(true);
            pingTimer = window.setInterval(() => {
              if (ws.readyState === WebSocket.OPEN) {
                ws.send('ping');
              }
            }, 25000);
          }
        };

        ws.onmessage = (evt) => {
          if (evt.data === 'pong') return;
          try {
            const msg = JSON.parse(evt.data);
            if (msg.event === 'DASHBOARD_UPDATED') {
              callbacksRef.current.onDashboardUpdated?.();
            } else if (msg.event === 'MCP_ACTIVITY' && msg.data) {
              callbacksRef.current.onMcpActivity?.(msg.data as McpActivityItem);
            }
          } catch {
            // Ignore non-JSON control messages
          }
        };

        ws.onclose = () => {
          setConnected(false);
          if (pingTimer) window.clearInterval(pingTimer);
          if (!cancelled) {
            reconnectTimer = window.setTimeout(connect, 3000);
          }
        };

        ws.onerror = () => {
          ws.close();
        };
      } catch {
        if (!cancelled) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      }
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [enabled]);

  return { connected };
}
