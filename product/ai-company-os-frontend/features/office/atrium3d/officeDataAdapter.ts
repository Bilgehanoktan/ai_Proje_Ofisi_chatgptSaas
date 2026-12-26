import type {Office3DFloorLayer} from '../office3dEngine';
import {computeBuildingCapacityReport, type BuildingCapacityReport} from './layoutSchema';
import {isPassiveRoomLifecycle} from './navigationGraph';

export type AtriumDataSource = 'LIVE_SNAPSHOT' | 'SYNTHETIC_PREVIEW';
export type AtriumFreshness = 'FRESH' | 'STALE' | 'UNKNOWN';

export type AtriumPortalLink = {
  portalId: string;
  fromFloorId: string;
  toFloorId: string;
  portalType: string;
  lifecycle: string;
};

export type AtriumMutationCapabilities = {
  canApprove: boolean;
  canReject: boolean;
  canRetry: boolean;
  reason:
    | 'SYNTHETIC_PREVIEW_READONLY'
    | 'STALE_SNAPSHOT_MUTATIONS_LOCKED'
    | 'POLICY_GATED_LIVE_ENABLED';
};

export type AtriumSceneDataModel = {
  dataSource: AtriumDataSource;
  freshness: AtriumFreshness;
  activeRevision: string;
  lastAppliedSeq: number;
  layers: Office3DFloorLayer[];
  portals: AtriumPortalLink[];
  capacityReport: BuildingCapacityReport;
  strippedPassiveAgents: number;
  mutationCapabilities: AtriumMutationCapabilities;
};

export type RawPortalLike = {
  portal_id: string;
  from_floor_id: string;
  to_floor_id: string;
  portal_type: string;
  lifecycle: string;
};

export type AdaptOfficeSnapshotsParams = {
  layers: Office3DFloorLayer[];
  portals?: RawPortalLike[];
  isSyntheticPreview: boolean;
  connectivity?: 'FRESH' | 'STALE' | string;
  activeRevision?: string;
  lastAppliedSeq?: number;
};

const CANONICAL_STATES = new Set([
  'IDLE',
  'RUNNING',
  'HANDOFF',
  'MEETING',
  'APPROVAL_PENDING',
  'ERROR',
  'COMPLETED',
  'BLOCKED',
]);

/**
 * Preserves IDLE and all canonical backend operational states without collapsing
 * IDLE into active states.
 */
export function normalizeOperationalState(raw: string | undefined | null): string {
  if (!raw) return 'IDLE';
  const upper = raw.trim().toUpperCase();
  return CANONICAL_STATES.has(upper) ? upper : 'IDLE';
}

export function normalizeFreshness(raw: string | undefined | null): AtriumFreshness {
  if (!raw) return 'UNKNOWN';
  const upper = raw.trim().toUpperCase();
  if (upper === 'FRESH') return 'FRESH';
  if (upper === 'STALE') return 'STALE';
  return 'UNKNOWN';
}

/**
 * Faz 4 — Adapts live Office snapshots or synthetic preview datasets into a
 * normalized, read-only AtriumSceneDataModel:
 * - Preserves IDLE operational state
 * - Defensively strips any agent erroneously assigned to RESERVED/PLANNED passive rooms
 * - Explicitly locks approve/reject/retry mutations until Faz 5 backend contract exists
 */
export function adaptOfficeSnapshotsToAtrium(
  params: AdaptOfficeSnapshotsParams
): AtriumSceneDataModel {
  let strippedPassiveAgents = 0;

  const sanitizedLayers: Office3DFloorLayer[] = [...params.layers]
    .sort((a, b) => a.floor_index - b.floor_index)
    .map(layer => {
      const passiveRoomIds = new Set(
        layer.rooms
          .filter(r => isPassiveRoomLifecycle(r.lifecycle))
          .map(r => r.room_id)
      );

      const safeAgents = layer.agents
        .filter(agent => {
          if (passiveRoomIds.has(agent.room_id)) {
            strippedPassiveAgents += 1;
            return false;
          }
          return true;
        })
        .map(agent => ({
          ...agent,
          operational_state: normalizeOperationalState(agent.operational_state),
        }));

      return {
        ...layer,
        agents: safeAgents,
      };
    });

  const portals: AtriumPortalLink[] = (params.portals ?? []).map(p => ({
    portalId: p.portal_id,
    fromFloorId: p.from_floor_id,
    toFloorId: p.to_floor_id,
    portalType: p.portal_type,
    lifecycle: p.lifecycle,
  }));

  const capacityReport = computeBuildingCapacityReport(sanitizedLayers);

  const freshness: AtriumFreshness = params.isSyntheticPreview
    ? 'FRESH'
    : normalizeFreshness(params.connectivity);

  const liveFreshEnabled = !params.isSyntheticPreview && freshness === 'FRESH';

  return {
    dataSource: params.isSyntheticPreview ? 'SYNTHETIC_PREVIEW' : 'LIVE_SNAPSHOT',
    freshness,
    activeRevision: params.activeRevision ?? 'rev-1',
    lastAppliedSeq: params.lastAppliedSeq ?? 0,
    layers: sanitizedLayers,
    portals,
    capacityReport,
    strippedPassiveAgents,
    mutationCapabilities: liveFreshEnabled
      ? {
          canApprove: true,
          canReject: true,
          canRetry: true,
          reason: 'POLICY_GATED_LIVE_ENABLED',
        }
      : {
          canApprove: false,
          canReject: false,
          canRetry: false,
          reason: params.isSyntheticPreview
            ? 'SYNTHETIC_PREVIEW_READONLY'
            : 'STALE_SNAPSHOT_MUTATIONS_LOCKED',
        },
  };
}
