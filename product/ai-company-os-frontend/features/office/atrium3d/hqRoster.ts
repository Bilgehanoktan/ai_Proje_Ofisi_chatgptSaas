import type {Office3DAgent, Office3DFloorLayer} from '../office3dEngine';
import {HQ_ZONES_23} from './hqMasterPlan';

type CatalogEntry = {
  catalog_id: string;
  department_slug: string;
  department_name: string;
  display_name: string;
  role: string;
  admission_status: 'ACTIVE_IN_OFFICE' | 'CATALOG_TEMPLATE';
  live_agent_instance_id: string | null;
};

type Page = {
  filtered_total: number;
  catalog_total: number;
  total_pages: number;
  page: number;
  page_size: number;
  items: CatalogEntry[];
};

const zones = new Map(HQ_ZONES_23.filter(z => z.wing !== 'core').map(z => [z.catalogCode, z]));
const templatePrefix = 'hq-template:';
export const isTemplateId = (id: string | null) => !!id?.startsWith(templatePrefix);
export const isTemplate = (agent: Office3DAgent) => isTemplateId(agent.agent_instance_id);

// Only admit explicitly unassigned templates to the visual layer. Active catalog
// entries come exclusively from authorized floor snapshots, never the directory.
export async function readOfficeCatalog(signal: AbortSignal) {
  const assignedZones = new Map<string, string>();
  const ids = new Set<string>();
  const templates: CatalogEntry[] = [];
  let pages = 1;
  let total = 0;
  for (let page = 1; page <= pages; page++) {
    const response = await fetch('/api/ceo/catalog/agents?status=ALL&page_size=100&page=' + page, {
      signal, cache: 'no-store', method: 'GET',
    });
    if (!response.ok) throw new Error('CATALOG_UNAVAILABLE');
    const data: Page = await response.json();
    if (page === 1) {
      total = data.catalog_total;
      if (!Number.isSafeInteger(total) || total < 1 || total > 10000) throw new Error('INVALID_CATALOG_SIZE');
      pages = Math.ceil(total / 100);
    }
    if (data.page !== page || data.page_size !== 100 || data.total_pages !== pages ||
        data.filtered_total !== total || data.catalog_total !== total || !Array.isArray(data.items) ||
        data.items.length !== Math.min(100, total - ids.size)) throw new Error('INCOMPLETE_CATALOG');
    for (const item of data.items) {
      if (typeof item.catalog_id !== 'string' || !item.catalog_id || ids.has(item.catalog_id)) {
        throw new Error('INVALID_CATALOG_ID');
      }
      ids.add(item.catalog_id);
      if (item.admission_status === 'ACTIVE_IN_OFFICE') {
        // These bindings only identify a department for an already visible floor agent.
        const id = item.live_agent_instance_id;
        const zone = zones.get(item.department_slug);
        if (typeof id !== 'string' || !id || !zone || assignedZones.has(id)) {
          throw new Error('INVALID_CATALOG_BINDING');
        }
        assignedZones.set(id, zone.id);
        continue;
      }
      if (item.admission_status !== 'CATALOG_TEMPLATE' || item.live_agent_instance_id !== null ||
          !zones.has(item.department_slug) ||
          ![item.display_name, item.department_name, item.role].every(s => typeof s === 'string' && s.trim())) {
        throw new Error('INVALID_CATALOG_TEMPLATE');
      }
      templates.push(item);
    }
  }
  return {templates, assignedZones};
}

export function withOfficeTemplates(layer: Office3DFloorLayer, entries: CatalogEntry[]): Office3DFloorLayer {
  if (layer.floor_id !== 'hq-unified' || !entries.length) return layer;
  const agents = [...layer.agents];
  // Size each grid to the actual department. The 78 physical stations are not
  // duplicated and no placement, route, workload or authority is created.
  for (const [slug, zone] of zones) {
    const group = entries.filter(e => e.department_slug === slug);
    if (!group.length) continue;
    const occupied = layer.agents.filter(a => a.room_id === zone.id);
    const capacity = group.length + occupied.length * 4;
    const cols = Math.ceil(Math.sqrt(capacity * zone.w / zone.h));
    const rows = Math.ceil(capacity / cols);
    const positions = Array.from({length: rows * cols}, (_, i) => ({
      x: zone.x + 0.2 + ((i % cols) + 0.5) * (zone.w - 0.4) / cols,
      y: zone.y + 0.2 + (Math.floor(i / cols) + 0.5) * (zone.h - 0.4) / rows,
    }));
    const nearSeat = (p: {x: number; y: number}) =>
      occupied.some(a => Math.hypot(a.anchor_x - p.x, a.anchor_y - p.y) < 0.22);
    positions.sort((a, b) => Number(nearSeat(a)) - Number(nearSeat(b)));
    for (const [index, item] of group.entries()) {
      const {x, y} = positions[index];
      agents.push({
        agent_instance_id: templatePrefix + item.catalog_id, display_name: item.display_name,
        role: item.role, department_name: item.department_name, department_color: zone.targetColor,
        floor_id: layer.floor_id, room_id: zone.id, station_id: '', anchor_x: x, anchor_y: y,
        operational_state: 'CATALOG_STANDBY', last_tokens: 0,
      });
    }
  }
  return {...layer, agents};
}
