'use client';

import {useCallback, useEffect, useRef, useState} from 'react';
import type {Reading} from './company';
import {hqDocument} from './document';
import HqOperationsDock from './HqOperationsDock';
import type {OfficeSession} from './stage';

export default function Headquarters({company}: {company: boolean}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const sessionRef = useRef<OfficeSession | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  const [reading, setReading] = useState<Reading | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const loadCompanySnapshot = useCallback(async (signal?: AbortSignal) => {
    if (!company) return;
    setRefreshing(true);
    const deadline = AbortSignal.timeout(15000);
    const combined = signal ? AbortSignal.any([signal, deadline]) : deadline;
    try {
      const {readCompany} = await import('./company');
      const snapshot = await readCompany(combined);
      if (!signal?.aborted) {
        setReading(snapshot);
        sessionRef.current?.updateCompany(snapshot);
      }
    } catch {
      if (!signal?.aborted) {
        const fallback: Reading = {label: 'Şirket · Veri alınamadı', agents: [], metrics: {}};
        setReading(fallback);
        sessionRef.current?.updateCompany(fallback);
      }
    } finally {
      if (!signal?.aborted) setRefreshing(false);
    }
  }, [company]);

  useEffect(() => {
    const host = frame.current;
    if (!host) return;
    let started = false;
    const controller = new AbortController();
    const {signal} = controller;
    async function start() {
      if (started || !host?.contentDocument?.getElementById('canvas-container')) return;
      started = true;
      try {
        const {mountOffice} = await import('./stage');
        if (signal.aborted || !host.contentWindow) return;
        sessionRef.current = mountOffice(host.contentWindow, company);
      } catch {
        if (!signal.aborted) setFailed(true);
        return;
      }
      if (company) {
        await loadCompanySnapshot(signal);
      }
    }
    host.addEventListener('load', start);
    void start();
    return () => {
      controller.abort();
      host.removeEventListener('load', start);
      sessionRef.current?.dispose();
      sessionRef.current = undefined;
    };
  }, [company, loadCompanySnapshot]);

  if (failed) return <main role="alert">HQ yüklenemedi. <a href="/office">Canlı ofise dön</a></main>;
  return (
    <>
      <iframe
        ref={frame}
        title="AI Company OS · Merkezi Atrium"
        srcDoc={hqDocument}
        style={{position: 'fixed', inset: 0, width: '100%', height: '100%', border: 0, zIndex: 10, background: '#eef2f6'}}
      />
      <HqOperationsDock
        company={company}
        reading={reading}
        refreshing={refreshing}
        onRefreshCompany={() => void loadCompanySnapshot()}
      />
    </>
  );
}
