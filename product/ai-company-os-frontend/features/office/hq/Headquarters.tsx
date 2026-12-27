'use client';

import {useEffect, useRef, useState} from 'react';
import {hqDocument} from './document';
import type {OfficeSession} from './stage';

export default function Headquarters({company}: {company: boolean}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const host = frame.current;
    if (!host) return;
    let session: OfficeSession | undefined;
    let started = false;
    const controller = new AbortController();
    const {signal} = controller;
    async function start() {
      if (started || !host?.contentDocument?.getElementById('canvas-container')) return;
      started = true;
      try {
        const {mountOffice} = await import('./stage');
        if (signal.aborted || !host.contentWindow) return;
        session = mountOffice(host.contentWindow, company);
      } catch {
        if (!signal.aborted) setFailed(true);
        return;
      }
      if (!company) return;
      const deadline = AbortSignal.timeout(15000);
      try {
        const {readCompany} = await import('./company');
        const snapshot = await readCompany(AbortSignal.any([signal, deadline]));
        if (!signal.aborted) session.updateCompany(snapshot);
      } catch {
        if (!signal.aborted) session.updateCompany({label: 'Şirket · Veri alınamadı', agents: [], metrics: {}});
      }
    }
    host.addEventListener('load', start);
    void start();
    return () => {
      controller.abort();
      host.removeEventListener('load', start);
      session?.dispose();
    };
  }, [company]);

  if (failed) return <main role="alert">HQ yüklenemedi. <a href="/office?view=floors">Kat görünümüne dön</a></main>;
  return <iframe ref={frame} title="AI Company OS · Merkezi Atrium" srcDoc={hqDocument}
    style={{position: 'fixed', inset: 0, width: '100%', height: '100%', border: 0, zIndex: 10, background: '#eef2f6'}} />;
}
