'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { api, USE_MOCK, type RuleResultView, type TaskStatus, type Verdict } from '@/lib/api';
import { mockApi } from '@/mocks/db';

export interface TaskEventHandlers {
  onOpen?: () => void | Promise<void>;
  onRuleDone: (ruleKey: string, verdict: Verdict) => void;
  onTaskStatus: (status: TaskStatus) => void;
}

/**
 * SSE 进度流订阅（rule_done / task_status / heartbeat）。
 * - 真实模式：EventSource /api/v1/projects/{id}/events（Next rewrites 代理，同源无 CORS）。
 * - mock 模式：mocks/db 事件发射器，逐项点亮验证 UI。
 * 断线重连由浏览器 EventSource 自动完成；重连后通过 GET rules 增量对齐（上层负责）。
 */
export function useTaskEvents(projectId: string | undefined, handlers: TaskEventHandlers) {
  const [connected, setConnected] = useState(false);
  const [lastBeat, setLastBeat] = useState<number | null>(null);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    if (!projectId) return;

    if (USE_MOCK) {
      setConnected(true);
      void handlersRef.current.onOpen?.();
      const unsubscribe = mockApi.subscribe(projectId, (ev) => {
        if (ev.type === 'rule_done') {
          handlersRef.current.onRuleDone(ev.rule_key, ev.verdict);
        } else if (ev.type === 'task_status') {
          handlersRef.current.onTaskStatus(ev.status as TaskStatus);
        } else if (ev.type === 'heartbeat') {
          setLastBeat(Date.now());
        }
      });
      return unsubscribe;
    }

    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let closed = false;

    const connect = () => {
      es = new EventSource(api.eventsUrl(projectId));
      es.onopen = () => {
        setConnected(true);
        void handlersRef.current.onOpen?.();
      };
      es.onerror = () => {
        setConnected(false);
        // 浏览器自动重连；仅兜底清理
        if (es?.readyState === EventSource.CLOSED && !closed) {
          retryTimer = setTimeout(connect, 3000);
        }
      };
      es.addEventListener('rule_done', (e) => {
        try {
          const data = JSON.parse((e as MessageEvent).data) as { rule_key: string; verdict: Verdict };
          handlersRef.current.onRuleDone(data.rule_key, data.verdict);
        } catch {
          /* 忽略坏帧 */
        }
      });
      es.addEventListener('task_status', (e) => {
        try {
          const data = JSON.parse((e as MessageEvent).data) as { status: TaskStatus };
          handlersRef.current.onTaskStatus(data.status);
        } catch {
          /* ignore */
        }
      });
      es.addEventListener('heartbeat', () => setLastBeat(Date.now()));
    };

    connect();

    return () => {
      closed = true;
      if (retryTimer) clearTimeout(retryTimer);
      es?.close();
    };
  }, [projectId]);

  return { connected, lastBeat };
}

/** 按 rule_key 把 SSE 事件合并进规则结果列表（乐观更新 UI） */
export function mergeRuleEvent(
  rules: RuleResultView[],
  ruleKey: string,
  verdict: Verdict,
  lookup: (key: string) => Partial<RuleResultView> | undefined,
): RuleResultView[] {
  return rules.map((r) => {
    if (r.rule_key !== ruleKey || r.status === 'done') return r;
    const detail = lookup(ruleKey);
    const merged: RuleResultView = {
      ...r,
      ...(detail ?? {}),
      verdict,
      status: 'done',
      finished_at: new Date().toISOString(),
    };
    return merged;
  });
}
