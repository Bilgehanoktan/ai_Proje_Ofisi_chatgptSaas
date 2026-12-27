// Static, script-free document. Application code and styles stay isolated from the dashboard.
export const hqDocument = String.raw`<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AI Company OS — 3D Merkezi Atrium & 18 Departman HQ</title>
<style>

*,::before,::after{border:0 solid #e2e8f0}
body{line-height:1.5;-webkit-tap-highlight-color:transparent}
button,input,a{font:inherit;color:inherit;line-height:inherit;margin:0;padding:0;background:transparent;text-decoration:none}
button,a{cursor:pointer}
input{min-width:0}
:focus-visible{outline:3px solid #0284c7;outline-offset:2px}
canvas{display:block}
.fixed{position:fixed}.absolute{position:absolute}.relative{position:relative}
.flex{display:flex}.grid{display:grid}.hidden{display:none}.flex-1{flex:1 1 0%}.flex-shrink-0{flex-shrink:0}
.flex-col{flex-direction:column}.flex-wrap{flex-wrap:wrap}.items-start{align-items:flex-start}.items-center{align-items:center}
.justify-center{justify-content:center}.justify-between{justify-content:space-between}.grid-cols-4{grid-template-columns:repeat(4,minmax(0,1fr))}
.z-20{z-index:20}.z-40{z-index:40}.w-full{width:100%}.min-w-0{min-width:0}.max-w-xs{max-width:20rem}.ml-auto{margin-left:auto}
.border{border-width:1px}.border-l{border-left-width:1px}.border-b{border-bottom-width:1px}
.rounded{border-radius:4px}.rounded-sm{border-radius:2px}.rounded-md{border-radius:6px}.rounded-lg{border-radius:8px}.rounded-xl{border-radius:12px}.rounded-2xl{border-radius:16px}.rounded-full{border-radius:9999px}
.shadow-lg{box-shadow:0 10px 15px -3px #0001,0 4px 6px -4px #0002}
.shadow-xl{box-shadow:0 20px 25px -5px #0001,0 8px 10px -6px #0002}
.overflow-y-auto{overflow-y:auto}.truncate{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pointer-events-none{pointer-events:none}.pointer-events-auto{pointer-events:auto}.cursor-pointer{cursor:pointer}
.text-left{text-align:left}.text-center{text-align:center}.uppercase{text-transform:uppercase}.tabular-nums{font-variant-numeric:tabular-nums}
.font-bold{font-weight:700}.font-semibold{font-weight:600}.font-medium{font-weight:500}.tracking-wide{letter-spacing:.025em}.tracking-wider{letter-spacing:.05em}
.text-xs{font-size:12px;line-height:16px}.text-sm{font-size:14px;line-height:20px}
.leading-tight{line-height:1.25}.leading-snug{line-height:1.375}.leading-relaxed{line-height:1.625}
.text-white{color:white}
.accent-amber-500{accent-color:#f59e0b}
.accent-sky-500{accent-color:#0ea5e9}
.bg-amber-500{background-color:#f59e0b}
.bg-amber-500\/15{background-color:#f59e0b26}
.bg-amber-500\/20{background-color:#f59e0b33}
.bg-emerald-500{background-color:#10b981}
.bg-emerald-500\/20{background-color:#10b98133}
.bg-emerald-600{background-color:#059669}
.bg-rose-500{background-color:#f43f5e}
.bg-rose-500\/20{background-color:#f43f5e33}
.bg-rose-600{background-color:#e11d48}
.bg-sky-500{background-color:#0ea5e9}
.bg-sky-500\/12{background-color:#0ea5e91f}
.bg-sky-500\/20{background-color:#0ea5e933}
.bg-slate-500\/10{background-color:#64748b1a}
.bg-slate-950{background-color:#020617}
.bg-violet-500{background-color:#8b5cf6}
.bg-violet-500\/20{background-color:#8b5cf633}
.border-amber-500\/40{border-color:#f59e0b66}
.border-amber-500\/45{border-color:#f59e0b73}
.border-sky-500\/35{border-color:#0ea5e959}
.border-sky-500\/60{border-color:#0ea5e999}
.border-slate-400\/15{border-color:#94a3b826}
.border-slate-400\/20{border-color:#94a3b833}
.border-slate-400\/25{border-color:#94a3b840}
.border-slate-700\/60{border-color:#33415599}
.bottom-3{bottom:12.0px}
.focus\:border-sky-500:focus{border-color:#0ea5e9}
.gap-1{gap:4.0px}
.gap-1\.5{gap:6.0px}
.gap-2{gap:8.0px}
.gap-2\.5{gap:10.0px}
.h-2{height:8.0px}
.h-2\.5{height:10.0px}
.h-3\.5{height:14.0px}
.h-7{height:28.0px}
.hover\:bg-emerald-500:hover{background-color:#10b981}
.hover\:bg-rose-500:hover{background-color:#f43f5e}
.hover\:bg-sky-500\/20:hover{background-color:#0ea5e933}
.hover\:border-sky-500:hover{border-color:#0ea5e9}
.left-0{left:0.0px}
.left-3{left:12.0px}
.max-h-40{max-height:160.0px}
.max-h-56{max-height:224.0px}
.mb-1{margin-bottom:4.0px}
.mt-0\.5{margin-top:2.0px}
.mt-2{margin-top:8.0px}
.mt-2\.5{margin-top:10.0px}
.my-2\.5{margin-block:10.0px}
.p-1{padding:4.0px}
.p-1\.5{padding:6.0px}
.p-2{padding:8.0px}
.p-2\.5{padding:10.0px}
.p-3\.5{padding:14.0px}
.pb-2{padding-bottom:8.0px}
.pl-1{padding-left:4.0px}
.pl-2{padding-left:8.0px}
.pt-0\.5{padding-top:2.0px}
.pt-1{padding-top:4.0px}
.px-1{padding-inline:4.0px}
.px-1\.5{padding-inline:6.0px}
.px-2{padding-inline:8.0px}
.px-2\.5{padding-inline:10.0px}
.px-3{padding-inline:12.0px}
.px-3\.5{padding-inline:14.0px}
.py-0\.5{padding-block:2.0px}
.py-1{padding-block:4.0px}
.py-1\.5{padding-block:6.0px}
.py-2{padding-block:8.0px}
.right-0{right:0.0px}
.right-3{right:12.0px}
.space-y-1 > :not(.hidden) ~ :not(.hidden){margin-top:4.0px}
.space-y-1\.5 > :not(.hidden) ~ :not(.hidden){margin-top:6.0px}
.space-y-2 > :not(.hidden) ~ :not(.hidden){margin-top:8.0px}
.text-\[10px\]{font-size:10px}
.text-\[11px\]{font-size:11px}
.text-\[9px\]{font-size:9px}
.text-amber-500{color:#f59e0b}
.text-emerald-500{color:#10b981}
.text-rose-500{color:#f43f5e}
.text-sky-500{color:#0ea5e9}
.text-slate-200{color:#e2e8f0}
.text-slate-900{color:#0f172a}
.text-violet-500{color:#8b5cf6}
.top-16{top:64.0px}
.top-20{top:80.0px}
.top-3{top:12.0px}
.top-8{top:32.0px}
.w-2{width:8.0px}
.w-2\.5{width:10.0px}
.w-3\.5{width:14.0px}
.w-32{width:128.0px}
.w-44{width:176.0px}
.w-7{width:28.0px}
.w-72{width:288.0px}

@media(min-width:640px){.sm\:w-36{width:144px}.sm\:w-80{width:320px}.sm\:max-w-md{max-width:448px}.sm\:flex{display:flex}}
@media(min-width:1024px){.lg\:flex{display:flex}}
@media(min-width:1280px){.xl\:flex{display:flex}}
@media(min-width:1536px){.\32 xl\:block{display:block}}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  width: 100%;
  height: 100%;
  overflow: hidden;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  background: #0f172a;
  user-select: none;
}
.font-mono-code { font-family: 'JetBrains Mono', ui-monospace, monospace; }
#canvas-container {
  position: fixed;
  inset: 0;
  width: 100%;
  height: 100%;
  cursor: grab;
}
#canvas-container:active { cursor: grabbing; }
.glass-panel {
  background: rgba(15, 23, 42, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.28);
  color: #f8fafc;
  transform: translateZ(0);
}
.light-mode .glass-panel {
  background: rgba(255, 255, 255, 0.96);
  border: 1px solid rgba(15, 23, 42, 0.14);
  color: #0f172a;
}
.light-mode .sub-text { color: #475569; }
.sub-text { color: #94a3b8; }
.light-mode .pill-btn {
  background: rgba(241, 245, 249, 0.92);
  color: #334155;
  border-color: rgba(15, 23, 42, 0.12);
}
.pill-btn {
  background: rgba(30, 41, 59, 0.86);
  color: #cbd5e1;
  border: 1px solid rgba(148, 163, 184, 0.22);
  transition: all 0.15s ease;
}
.pill-btn:hover { border-color: #38bdf8; }
.pill-btn.active {
  background: #0ea5e9;
  color: #ffffff;
  border-color: #0ea5e9;
}
#label-layer {
  position: fixed;
  inset: 0;
  pointer-events: none;
  overflow: hidden;
  z-index: 10;
  contain: layout style paint;
  transform: translateZ(0);
}
.float-label {
  position: absolute;
  transform: translate(-50%, -50%);
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.01em;
  white-space: nowrap;
  pointer-events: auto;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 5px;
  background: rgba(15, 23, 42, 0.84);
  color: #f8fafc;
  border: 1px solid rgba(255, 255, 255, 0.16);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.22);
  transition: opacity 0.18s ease, transform 0.15s ease;
}
.light-mode .float-label {
  background: rgba(255, 255, 255, 0.94);
  color: #0f172a;
  border: 1px solid rgba(15, 23, 42, 0.14);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.12);
}
.float-label:hover { transform: translate(-50%, -50%) scale(1.06); z-index: 25; }
.desk-label {
  position: absolute;
  transform: translate(-50%, -50%);
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
  pointer-events: none;
  background: rgba(15, 23, 42, 0.82);
  color: #e2e8f0;
  border: 1px solid rgba(148, 163, 184, 0.28);
}
.light-mode .desk-label {
  background: rgba(255, 255, 255, 0.92);
  color: #1e293b;
  border-color: rgba(15, 23, 42, 0.15);
}
#minimap-canvas { display: block; cursor: crosshair; border-radius: 10px; }
::-webkit-scrollbar { width: 5px; height: 5px; }
::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.35); border-radius: 999px; }
body{font-family:Inter,'Segoe UI',Arial,sans-serif}
header{z-index:35!important}
#canvas-container canvas{touch-action:none;width:100%;height:100%}
.pill-btn.active,.light-mode .pill-btn.active{background:#0375ac;color:white;border-color:#036da2}
.light-mode .text-amber-500{color:#984608}.light-mode .text-sky-500{color:#0369a1}.light-mode .text-emerald-500{color:#047857}
#search-results{width:min(340px,85vw);top:calc(100% + 5px)}
#search-results button span:nth-child(2){flex:1}
#search-results button:hover{background:#0284c726}
#tools{max-height:calc(100vh - 148px);overflow:auto;border-radius:16px}
#inspector-panel{top:72px;max-height:calc(100vh - 285px)!important}
#inspect-open,#tools-open,#close-detail{display:none}
#insp-title,#ac-name,#ac-route{white-space:normal;overflow-wrap:anywhere}
#inspector-panel > div:first-child > :last-child{flex-shrink:0}
#event-log-drawer{font-variant-numeric:tabular-nums}
#ac-terminal{overflow-wrap:anywhere;white-space:pre-line}
#source{font-size:10px;line-height:14px;font-weight:600;color:#0369a1}
body:not(.light-mode) #source{color:#7dd3fc}
#tools a{display:block;text-align:center}
#tools summary{cursor:pointer}
#rooms{display:grid;gap:4px}
#rooms button{padding:4px;text-align:left;border-radius:6px}
#rooms button:hover{background:#0284c72e}
#activity{width:100%;overflow-wrap:anywhere}
#mini select{max-width:140px;color:inherit;background:transparent;font-size:11px}
#mini option{color:#0f172a}
#mini>div{gap:4px}
#log{width:min(448px,calc(100vw - 270px))}
#log:has(#event-log-drawer:not(.hidden)){z-index:30}
#tools:has(details:not([open])){scrollbar-width:thin}
@media(max-width:1370px){header .xl\\:flex{display:none}}
@media(max-width:1190px),(max-height:690px){
 #tools-open,#inspect-open,#close-detail{display:block}
 #tools,#inspector-panel{display:none;top:var(--panel-top,112px);max-height:calc(100vh - var(--panel-top,112px) - 12px)!important;z-index:32}
 #tools.open{display:flex}#inspector-panel.open{display:block}
 #tools{width:204px;background:#64748b33;padding:4px}#tools .w-44{width:100%}
 #inspector-panel{width:min(340px,calc(100vw - 24px))}
 header>div:first-child{width:100%;justify-content:space-between}
 header>div:nth-child(2){width:100%;justify-content:center}
 #log{width:calc(100vw - 210px)}
 #mini{padding:6px}
 #mini canvas{width:150px;height:auto}
 #mini>div>span:first-child{display:none}
 #mini>div{justify-content:center}
 #search-results{left:0;width:min(310px,78vw)}
}
@media(max-width:760px){
 header{gap:4px!important;inset:6px 6px auto!important}
 header>div:first-child{padding:5px 8px;gap:4px!important}
 header>div:first-child>div:nth-child(2){flex:1}
 header>div:first-child .text-xs{font-size:11px}
 header>div:nth-child(2){display:grid;grid-template-columns:minmax(0,1fr) auto}
 header>div:nth-child(2)>div:nth-child(n+3){grid-column:1/-1;display:flex;border:0;padding:0}
 header>div:nth-child(2)>div:nth-child(n+3)>button{flex:1 0 auto}
 header button{min-height:29px;padding:3px 5px!important;font-size:11px!important;white-space:nowrap}
 #btn-approvals{justify-content:center}#approval-dot{display:none}
 #search-input{width:100%;font-size:16px;height:29px}#search-input::placeholder{font-size:11px}
 #mini{right:6px;bottom:6px}#mini canvas{width:116px}
 #mini select{max-width:116px}
 #log{left:6px;bottom:6px;width:calc(100vw - 148px)}
 #event-log-drawer{width:calc(100vw - 12px)}
 #btn-toggle-log{padding:8px}
 #tools,#inspector-panel{right:6px;left:auto}
 #tools{left:6px;right:auto}
 #insp-title{font-size:12px}
}
@media(max-width:369px){header button{padding:2px 3px!important;font-size:10px!important}header>div:first-child>div:first-child{display:none}}
@media(max-height:490px){#mini canvas{width:90px}#mini select{max-width:92px}#log{width:calc(100vw - 155px)}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
  </style>
</head>
<body class="light-mode">
  <div id="canvas-container"></div>
  <div id="label-layer"></div>

  <!-- Top HUD Bar (Single compact row on desktop) -->
  <header class="fixed top-3 left-3 right-3 z-20 flex flex-wrap items-center justify-between gap-2 pointer-events-none">
    <div class="glass-panel rounded-2xl px-3 py-1.5 flex items-center gap-2.5 shadow-lg pointer-events-auto">
      <div class="w-7 h-7 rounded-xl flex items-center justify-center font-bold text-[11px] text-slate-900" style="background: linear-gradient(135deg, #75d9d0, #38bdf8);">
        HQ
      </div>
      <div>
        <div class="text-xs font-bold leading-tight">AI Company OS · Atrium</div><div id="source" role="status">HQ yükleniyor…</div>
        <div class="hidden 2xl:block text-[10px] sub-text leading-tight">18 Cam Departman · CEO Kontrol</div>
      </div>
      <div class="hidden xl:flex items-center gap-1.5 pl-2 border-l border-slate-400/25">
        <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
        <span class="text-[11px] font-medium" id="hud-zoom-tier">LOD 1 · Şirket</span>
        <span class="text-[10px] sub-text tabular-nums px-1.5 py-0.5 rounded-md bg-slate-500/10" id="hud-fps">— FPS</span>
        <span class="text-[10px] sub-text tabular-nums px-1.5 py-0.5 rounded-md bg-slate-500/10" id="hud-labels">23 Etiket</span>
      </div>
        <button id="tools-open" aria-controls="tools" aria-expanded="false" class="pill-btn rounded-xl px-2 text-xs">Araçlar</button>
        <button id="inspect-open" aria-controls="inspector-panel" aria-expanded="false" class="pill-btn rounded-xl px-2 text-xs">İncele</button>
    </div>

    <!-- Search, Modes, Zoom, Flows, Scale & Approvals -->
    <div class="glass-panel rounded-2xl p-1 flex flex-wrap items-center gap-1 shadow-lg pointer-events-auto">
      <div class="relative">
        <input id="search-input" aria-label="Bölge, müdür, kimlik, durum veya görev ara" type="text" placeholder="Departman / ajan..." autocomplete="off"
          class="text-xs rounded-xl px-2.5 py-1 w-32 sm:w-36 outline-none bg-slate-500/10 border border-slate-400/25 focus:border-sky-500">
        <div id="search-results" class="hidden absolute left-0 right-0 top-8 glass-panel rounded-xl p-1 shadow-xl max-h-56 overflow-y-auto z-40"></div>
      </div>

      <div class="flex items-center gap-1" role="group" aria-label="Görünüm modu">
        <button id="btn-mode-atelier" type="button" class="pill-btn active text-[11px] font-medium px-2 py-1 rounded-xl">Atelier</button>
        <button id="btn-mode-cyber" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl">Siber</button>
        <button id="btn-mode-top" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl">2D</button>
      </div>

      <div class="hidden sm:flex items-center gap-1 pl-1 border-l border-slate-400/25" role="group" aria-label="Semantik zoom">
        <button id="btn-zoom-company" type="button" class="pill-btn active text-[11px] font-medium px-2 py-1 rounded-xl">Şirket</button>
        <button id="btn-zoom-dept" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl">Departman</button>
        <button id="btn-zoom-desk" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl">Masa</button>
      </div>

      <div class="flex items-center gap-1 pl-1 border-l border-slate-400/25">
        <button id="btn-flows" type="button" class="pill-btn active text-[11px] font-medium px-2 py-1 rounded-xl" title="Departmanlar arası görev devri akış çizgileri">Akışlar</button>
        <button id="btn-heatmap" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl" title="Departman bazlı bekleyen iş yoğunluğu ısı haritası">Isı Haritası</button>
        <button id="btn-scale" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl tabular-nums" title="Kalabalık ölçeğini değiştir (8 / 50 / 267 ajan)">50 Ajan</button>
        <button id="btn-pause" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl" title="Simülasyonu duraklat/devam ettir">Duraklat</button>
        <button id="btn-approvals" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-xl flex items-center gap-1" title="İnsan onayı veya hata bekleyen ajanlara odaklan">
          <span id="approval-dot" class="w-2 h-2 rounded-full bg-amber-500"></span>
          <span id="approval-count-label">Onay (3)</span>
        </button>
      </div>
    </div>
  </header>

  <!-- Left Wing Filter & Agent State Summary -->
  <aside id="tools" aria-label="Kanatlar ve katmanlar" class="fixed left-3 top-20 z-20 hidden lg:flex flex-col gap-2 pointer-events-auto">
    <div class="glass-panel rounded-2xl p-2 shadow-lg flex flex-col gap-1 w-44">
      <div class="text-[10px] font-semibold uppercase tracking-wider sub-text px-2 py-0.5">Kanat Filtresi</div><div class="text-[10px] sub-text px-2">Merkez her kanada dahil</div>
      <button type="button" data-wing="all" class="wing-btn pill-btn active text-left text-xs px-2.5 py-1.5 rounded-xl">Tümü (18 Departman)</button>
      <button type="button" data-wing="core" class="wing-btn pill-btn text-left text-xs px-2.5 py-1.5 rounded-xl">Merkez Atrium &amp; CEO</button>
      <button type="button" data-wing="north" class="wing-btn pill-btn text-left text-xs px-2.5 py-1.5 rounded-xl">Kuzey · Ürün (5)</button>
      <button type="button" data-wing="west" class="wing-btn pill-btn text-left text-xs px-2.5 py-1.5 rounded-xl">Batı · Ar-Ge &amp; Lab (5)</button>
      <button type="button" data-wing="east" class="wing-btn pill-btn text-left text-xs px-2.5 py-1.5 rounded-xl">Doğu · Büyüme (4)</button>
      <button type="button" data-wing="south" class="wing-btn pill-btn text-left text-xs px-2.5 py-1.5 rounded-xl">Güney · Uyum (4)</button>
    </div>

    <!-- Live Agent State Distribution -->
    <div class="glass-panel rounded-2xl p-2.5 shadow-lg w-44 text-[11px] space-y-1">
      <div class="text-[10px] font-semibold uppercase tracking-wider sub-text">Ajan Durum Makinesi</div><div id="population" class="font-semibold"></div>
      <div class="flex justify-between"><span class="flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-emerald-500"></span>RUNNING</span><span id="st-running" class="font-semibold tabular-nums">0</span></div>
      <div class="flex justify-between"><span class="flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-sky-500"></span>HANDOFF</span><span id="st-handoff" class="font-semibold tabular-nums">0</span></div>
      <div class="flex justify-between"><span class="flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-violet-500"></span>MEETING</span><span id="st-meeting" class="font-semibold tabular-nums">0</span></div>
      <div class="flex justify-between"><span class="flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-amber-500"></span>ONAY</span><span id="st-approval" class="font-semibold tabular-nums">0</span></div>
      <div class="flex justify-between"><span class="flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-rose-500"></span>HATA</span><span id="st-error" class="font-semibold tabular-nums">0</span></div>
        <div class="flex justify-between"><span>ENGELLENDİ</span><span id="st-blocked">0</span></div>
        <div id="st-other" class="sub-text"></div>
    </div>

    <!-- Real-Time Layer Filter -->
    <div class="glass-panel rounded-2xl p-2.5 shadow-lg w-44 text-[11px] space-y-1.5">
      <div class="text-[10px] font-semibold uppercase tracking-wider sub-text">Katman Filtresi</div>
      <label class="flex items-center justify-between cursor-pointer"><span>Cam Bölmeler</span><input id="lyr-glass" type="checkbox" checked class="accent-sky-500"></label>
      <label class="flex items-center justify-between cursor-pointer"><span>Duvar KPI Ekranı</span><input id="lyr-kpi" type="checkbox" checked class="accent-sky-500"></label>
      <label class="flex items-center justify-between cursor-pointer"><span>Görev Akışları</span><input id="lyr-flows" type="checkbox" checked class="accent-sky-500"></label>
      <label class="flex items-center justify-between cursor-pointer"><span>Ajanlar</span><input id="lyr-agents" type="checkbox" checked class="accent-sky-500"></label>
      <label class="flex items-center justify-between cursor-pointer"><span>Atrium Tavan/Bitki</span><input id="lyr-atrium" type="checkbox" checked class="accent-sky-500"></label>
      <label class="flex items-center justify-between cursor-pointer"><span>Isı Haritası</span><input id="lyr-heatmap" type="checkbox" class="accent-amber-500"></label>
    </div>

    <!-- Heatmap Legend (shown when heatmap is active) -->
    <div id="heatmap-legend" class="hidden glass-panel rounded-2xl p-2.5 shadow-lg w-44 text-[10px] space-y-1 border border-amber-500/40">
      <div class="font-semibold uppercase tracking-wider text-amber-500">Bekleyen İş Yoğunluğu</div>
      <div class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-sm bg-emerald-500"></span><span>0–3 Düşük kuyruk</span></div>
      <div class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-sm bg-amber-500"></span><span>4–8 Orta yoğunluk</span></div>
      <div class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-sm bg-rose-500"></span><span>9+ Yüksek darboğaz</span></div>
      <div class="sub-text pt-0.5 leading-tight">Gri · Veri yok</div>
    </div>

    <div id="follow-banner" class="hidden glass-panel rounded-2xl p-2.5 shadow-lg w-44 border border-sky-500/60">
      <div class="text-[10px] font-semibold uppercase tracking-wide text-sky-500">Kamera Takibi</div>
      <div id="follow-agent-name" class="text-xs font-bold mt-0.5 truncate">Ajan</div>
      <div id="follow-agent-route" class="text-[10px] sub-text truncate">Rota</div>
      <button id="btn-stop-follow" type="button" class="mt-2 w-full pill-btn text-[11px] font-medium py-1 rounded-lg">Takibi Bırak</button>
    </div>
  <div class="glass-panel rounded-2xl p-2 w-44 text-[11px] space-y-1 shadow-lg">
        <details><summary>Bölgeler ve kısayollar</summary>
          <p>1 / 2 / 3 yakınlık · WASD veya oklar ile kaydır · Boşluk ile duraklat · Sürükle veya iki parmakla yakınlaştır.</p>
          <div id="rooms"></div>
        </details>
        <a id="switch-source" class="pill-btn rounded-lg py-1" target="_top" href="/office?view=company">Şirket verisi</a>
        <a class="pill-btn rounded-lg py-1" target="_top" href="/office?view=floors">Katlar ve kule</a>
      </div>
    </aside>

  <!-- Right Inspector Drawer (Zone + Live Agent Mini-Terminal + Interactive Approvals) -->
  <aside id="inspector-panel" class="fixed right-3 top-16 z-20 glass-panel rounded-2xl p-3.5 shadow-xl w-72 sm:w-80 overflow-y-auto pointer-events-auto transition-all" style="max-height: calc(100vh - 255px);">
    <div class="flex items-start justify-between gap-2 pb-2 border-b border-slate-400/20">
      <div class="flex items-center gap-2 min-w-0">
        <span id="insp-dot" class="w-3.5 h-3.5 rounded-full flex-shrink-0" style="background:#75d9d0;"></span>
        <div class="min-w-0">
          <div id="insp-title" aria-live="polite" class="text-sm font-bold truncate">CEO &amp; Orchestrator</div>
          <div id="insp-sub" class="text-[11px] sub-text truncate">Merkez Komuta · #75D9D0</div>
        </div>
      </div>
      <div class="flex items-center gap-1 flex-shrink-0">
        <button id="btn-fly-desk" type="button" class="pill-btn text-[11px] font-medium px-2 py-1 rounded-lg">Yakınlaş</button>
        <button id="btn-toggle-insp" aria-label="Kart ayrıntılarını aç veya kapat" aria-expanded="true" type="button" class="pill-btn text-[11px] font-bold px-2 py-1 rounded-lg" title="Paneli daralt/aç">−</button>
          <button id="close-detail" class="pill-btn px-2 py-1 rounded-xl text-xs" aria-label="İncelemeyi kapat">×</button>
      </div>
    </div>

    <div id="insp-body"><div id="activity" class="mt-2 text-[11px] sub-text"></div>
      <!-- Selected Agent Card + Live Mini-Terminal & Recovery -->
      <div id="agent-card" aria-live="polite" class="hidden mt-2.5 p-2.5 rounded-xl bg-sky-500/12 border border-sky-500/35 space-y-2">
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <div class="text-xs font-bold truncate" id="ac-name">Ajan</div>
            <div class="flex items-center gap-1.5 mt-0.5">
              <span id="ac-state-badge" class="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-500">RUNNING</span>
              <span id="ac-role-badge" class="text-[10px] sub-text truncate">Uzman</span>
            </div>
          </div>
          <button id="btn-follow-agent" type="button" class="pill-btn text-[10px] font-semibold px-2 py-1 rounded-lg flex-shrink-0">Takip Et</button>
        </div>

        <div class="text-[11px] leading-snug" id="ac-task">Görev</div>

        <!-- Mini Terminal / Policy-Filtered Event Summary -->
        <div class="rounded-lg bg-slate-950 text-slate-200 p-2 font-mono-code text-[10px] leading-relaxed border border-slate-700/60" id="ac-terminal">
          <div>&gt; run_id: run_842a · policy: ALLOWED</div>
          <div>&gt; evidence: sha256:9c4f...a1b2</div>
          <div>&gt; status: aktif yürütüm (42ms)</div>
        </div>

        <div class="flex items-center justify-between gap-2 text-[10px] sub-text">
          <span id="ac-route" class="truncate">Rota</span>
          <button id="btn-retry-agent" type="button" class="hidden text-[10px] font-semibold px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white">Yeniden Dene</button>
        </div>
      </div>

      <!-- Interactive Human-in-the-Loop Approval Card -->
      <div id="approval-card" class="hidden mt-2.5 p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/45 space-y-1.5">
        <div class="flex items-center justify-between gap-1">
          <span class="text-[10px] font-bold uppercase tracking-wide text-amber-500">Örnek · İnsan Onayı Bekliyor</span>
          <span class="text-[10px] sub-text tabular-nums" id="ap-id">REQ-418</span>
        </div>
        <div class="text-xs font-semibold leading-snug" id="ap-title">Prod dağıtım kanıtı onayı</div>
        <div class="text-[11px] sub-text leading-snug" id="ap-detail">Policy Engine insan onayı gerektiriyor.</div>
        <div class="flex items-center gap-1.5 pt-1">
          <button id="btn-ap-approve" type="button" class="flex-1 text-[11px] font-semibold py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white transition">Onayla</button>
          <button id="btn-ap-reject" type="button" class="flex-1 text-[11px] font-semibold py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white transition">Reddet</button>
        </div>
      </div>

      <div class="grid grid-cols-4 gap-1 my-2.5">
        <div class="rounded-xl p-1.5 bg-slate-500/10 text-center">
          <div class="text-[9px] sub-text">Aktif Run</div>
          <div id="insp-runs" class="text-xs font-bold tabular-nums">14</div>
        </div>
        <div class="rounded-xl p-1.5 bg-slate-500/10 text-center">
          <div class="text-[9px] sub-text">Kuyruk</div>
          <div id="insp-backlog" class="text-xs font-bold tabular-nums text-sky-500">6</div>
        </div>
        <div class="rounded-xl p-1.5 bg-slate-500/10 text-center">
          <div class="text-[9px] sub-text">SLO</div>
          <div id="insp-slo" class="text-xs font-bold tabular-nums text-emerald-500">99.4%</div>
        </div>
        <div class="rounded-xl p-1.5 bg-slate-500/10 text-center">
          <div class="text-[9px] sub-text">Onay</div>
          <div id="insp-pending" class="text-xs font-bold tabular-nums text-amber-500">1</div>
        </div>
      </div>

      <div class="space-y-2 text-xs">
        <div>
          <div class="text-[10px] font-semibold uppercase tracking-wide sub-text">Mimari &amp; Cam Bölme</div>
          <div id="insp-arch" class="mt-0.5 leading-snug">Yükseltilmiş 360° tam cam köprü, bitkili atrium çemberi içinde.</div>
        </div>
        <div>
          <div class="text-[10px] font-semibold uppercase tracking-wide sub-text">Mobilya &amp; Müdür Odası</div>
          <div id="insp-furn" class="mt-0.5 leading-snug">Yarım daire komuta masası, insan CEO onay konsolu.</div>
        </div>
        <div>
          <div class="text-[10px] font-semibold uppercase tracking-wide sub-text">Duvar Performans Ekranı</div>
          <div id="insp-kpi" class="mt-0.5 leading-snug">Canlı run kuyruğu, insan onayı bekleyenler, global SLO özeti.</div>
        </div>
        <div>
          <div class="text-[10px] font-semibold uppercase tracking-wide sub-text">Komşuluk &amp; Policy Engine</div>
          <div id="insp-adj" class="mt-0.5 leading-snug">4 ana kanada doğrudan köprü; görsel yakınlık yetki vermez.</div>
        </div>
      </div>
    </div>
  </aside>

  <!-- Bottom-Left Live Event Ticker + Expandable Log -->
  <div id="log" class="fixed left-3 bottom-3 z-20 flex flex-col gap-1.5 max-w-xs sm:max-w-md pointer-events-auto">
    <div id="event-log-drawer" class="hidden glass-panel rounded-2xl p-2.5 shadow-xl max-h-40 overflow-y-auto space-y-1 text-[11px]"></div>
    <button id="btn-toggle-log" aria-expanded="false" type="button" class="glass-panel rounded-2xl px-3.5 py-2 shadow-lg flex items-center gap-2 text-[11px] text-left hover:border-sky-500 transition">
      <span class="w-2 h-2 rounded-full bg-sky-500 flex-shrink-0"></span>
      <span id="live-ticker" class="truncate flex-1">Ajanlar durum makinesine göre görev devri ve toplantı akışı yürütüyor...</span>
      <span class="text-[10px] sub-text font-semibold flex-shrink-0">Günlük</span>
    </button>
  </div>

  <!-- Bottom-Right Interactive Minimap -->
  <div id="mini" class="fixed right-3 bottom-3 z-20 glass-panel rounded-2xl p-2 shadow-xl pointer-events-auto">
    <div class="flex items-center justify-between mb-1 px-1">
      <span class="text-[10px] font-semibold uppercase tracking-wider sub-text">Şirket Mini Haritası</span>
      <select aria-label="Mini haritadan bölgeye git" id="map-go"></select>
    </div>
    <canvas id="minimap-canvas" aria-label="Plan. Bölge seçmek için üstteki listeyi kullanın." width="210" height="148"></canvas>
  </div>
</body>
</html>`;
