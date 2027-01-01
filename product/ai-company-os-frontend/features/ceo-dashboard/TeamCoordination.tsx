'use client';
import styles from './TeamCoordination.module.css';

export type Routing = {
  mode: 'auto' | 'project' | 'department' | 'specialist';
  target: string;
  interaction: 'auto' | 'handoff' | 'discussion';
};
export const defaultRoute: Routing = {mode: 'auto', target: '', interaction: 'auto'};
export type AgentChoice = {
  catalog_id: string; display_name: string; tier: string; department_slug: string; department_name: string;
};
export type CoordinationPlan = {
  coordination: Array<{task_id: string; actor: string; department: string; label: string; verb?: string; depends_on: string[]}>;
  execution_holds: string[];
  routing: Routing;
  classification: {approval_flags: string[]; operations: string[]; independent_reviews: string[]};
};
const VERB_LABELS: Record<string, string> = {
  DELEGATE: 'DELEGATE',
  HANDOFF: 'HANDOFF',
  REQUEST_SUPPORT: 'REQUEST_SUPPORT',
  DISCUSS: 'DISCUSS',
  REVIEW: 'REVIEW',
  CHALLENGE: 'CHALLENGE',
  ESCALATE: 'ESCALATE',
  RESUME: 'RESUME',
};
type Result = {task_id: string; output_text: string; display_name: string; is_mock: boolean};

export function reasonLabel(code: string) {
  const labels: Record<string, string> = {
    TEAM_NOT_ADMITTED: 'Etkin ve yetkili bir lider ile ayrı bir uzman gerekiyor.',
    INDEPENDENT_REVIEW_REQUIRED: 'Bu görev bağımsız denetim gerektiriyor. Üretim ekibine atanmadı.',
    SPECIALIST_NOT_ADMITTED: 'Uzmanın etkin yetkisi yok. Kadroyu kontrol edin.',
    DEPARTMENT_NOT_MANAGED: 'Bu departman CEO tarafından görevlendirilemez.',
    A3_EXTERNAL_PUBLISH: 'Dış yayın için ayrıca onay gerekir.',
    A3_NEW_PROJECT: 'Proje açılışı ayrıca onay gerektirir.',
  };
  if (code.includes('internal_coordination_meeting')) return 'İç koordinasyon toplantısı yetkisi kapalı.';
  return labels[code] ?? code;
}

export function RoutingControls({value, choices, disabled, onChange}: {
  value: Routing; choices: AgentChoice[]; disabled: boolean; onChange: (value: Routing) => void;
}) {
  const departments = Array.from(new Map(choices.map(c => [c.department_slug, c.department_name])));
  const direct = value.mode === 'specialist';
  return <fieldset className={styles.controls} disabled={disabled}>
    <legend>Görev dağılımı</legend>
    <label>Yönetim
      <select value={value.mode} onChange={e => onChange({...value, mode: e.target.value as Routing['mode'], target: ''})}>
        <option value="auto">Otomatik yönetim</option>
        <option value="project">CEO yönetiminde proje</option>
        <option value="department">Departmana görev ver</option>
        <option value="specialist">Doğrudan uzman görevi</option>
      </select>
    </label>
    {(direct || value.mode === 'department') && <label>{direct ? 'Yetkili uzman' : 'Departman'}
      <select required value={value.target} onChange={e => onChange({...value, target: e.target.value})}>
        <option value="">Seçin</option>
        {direct ? choices.filter(c => c.tier !== 'LEAD').map(c =>
          <option key={c.catalog_id} value={c.catalog_id}>{c.department_name} · {c.display_name}</option>)
          : departments.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select>
    </label>}
    <label>İş birliği
      <select value={value.interaction} onChange={e => onChange({...value, interaction: e.target.value as Routing['interaction']})}>
        <option value="auto">Hedefe göre seç</option>
        <option value="handoff">Sıralı iş devri</option>
        <option value="discussion">Tartışma ve karar</option>
      </select>
    </label>
  </fieldset>;
}

export function CoordinationTrail({plan, stages}: {plan?: CoordinationPlan | null; stages?: Result[]}) {
  if (!plan?.coordination?.length) return null;
  const tasks = new Map(plan.coordination.map(e => [e.task_id, e]));
  const results = new Map(stages?.map(s => [s.task_id, s]));
  const mock = stages?.some(s => s.is_mock);
  const {approval_flags, independent_reviews, operations} = plan.classification;
  return <section className={styles.trail} aria-label={stages ? 'Ekip görüşmeleri' : 'Planlanan görev akışı'}>
    <header><strong>{stages ? 'İş devirleri ve görüşler' : 'Planlanan görev akışı'}</strong>
      <small>{mock ? 'Sentetik test · ' : ''}{tasks.size} adım</small>
    </header>
    {operations.includes('ARCHITECT_ONLY') && <p>Yalnızca mimari belge hazırlanacak.</p>}
    {independent_reviews.length > 0 && <p>Bağımsız inceleme gerekiyor · {independent_reviews.join(', ')}</p>}
    {approval_flags.map(f => <p key={f}>{reasonLabel(f)}</p>)}
    {plan.execution_holds.map(h => <p key={h} role="alert">{reasonLabel(h)}</p>)}
    <ol>
      {plan.coordination.map((step, i) => {
        const stage = results.get(step.task_id);
        const from = step.depends_on.map(d => tasks.get(d)?.actor).filter(Boolean);
        const title = <>{step.verb && VERB_LABELS[step.verb] ? <small>[{VERB_LABELS[step.verb]}] </small> : null}<b>{step.label}</b> · {stage?.display_name ?? step.actor}
          {step.department && <small> · {step.department}</small>}</>;
        return <li key={step.task_id}>
          <span className={styles.number}>{i+1}</span>
          <div>{stage ? <details><summary>{title}</summary><p>{stage.output_text}</p></details> : title}
            {from.length > 0 && <small className={styles.source}>Girdi · {[...new Set(from)].join(' + ')}</small>}
            {stages && !stage && <small>Çıktı bekleniyor</small>}
          </div>
        </li>;
      })}
    </ol>
  </section>;
}
