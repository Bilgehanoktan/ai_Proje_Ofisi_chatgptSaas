export type AgentVisualMode = 'detailed' | 'instanced';

export type RegisteredAgentRecord = {
  agentInstanceId: string;
  floorId: string;
  roomId: string;
  stationId: string;
  displayName: string;
  role: string;
  departmentName: string;
  operationalState: string;
  mode: AgentVisualMode;
  meshKey: string;
  instanceId: number | null;
};

export type AgentRegistryInput = Omit<RegisteredAgentRecord, 'mode' | 'meshKey' | 'instanceId'>;

export type HitObjectLike = {
  uuid?: string;
  name?: string;
  userData?: Record<string, unknown>;
  parent?: HitObjectLike | null;
};

export type RaycasterHitLike = {
  object: HitObjectLike;
  instanceId?: number;
};

/**
 * Bidirectional visual-object <-> canonical agent_instance_id registry.
 * Eliminates P0 identity collisions when hybrid LOD renders detailed meshes (0..49)
 * alongside InstancedMesh batches whose local instanceId restarts at 0 (ag-50 -> ag-0 bug).
 */
export class AgentRegistry {
  private readonly detailedByMeshKey = new Map<string, RegisteredAgentRecord>();
  private readonly instancedByBatch = new Map<string, Map<number, RegisteredAgentRecord>>();
  private readonly byAgentId = new Map<string, RegisteredAgentRecord>();

  registerDetailedMesh(meshKey: string, input: AgentRegistryInput): RegisteredAgentRecord {
    const record: RegisteredAgentRecord = {
      ...input,
      mode: 'detailed',
      meshKey,
      instanceId: null,
    };
    this.detailedByMeshKey.set(meshKey, record);
    this.byAgentId.set(record.agentInstanceId, record);
    return record;
  }

  registerInstancedSlot(
    batchKey: string,
    instanceId: number,
    input: AgentRegistryInput
  ): RegisteredAgentRecord {
    if (!Number.isInteger(instanceId) || instanceId < 0) {
      throw new Error(`Invalid instanceId ${String(instanceId)} for batch ${batchKey}`);
    }
    const record: RegisteredAgentRecord = {
      ...input,
      mode: 'instanced',
      meshKey: batchKey,
      instanceId,
    };
    let batch = this.instancedByBatch.get(batchKey);
    if (!batch) {
      batch = new Map<number, RegisteredAgentRecord>();
      this.instancedByBatch.set(batchKey, batch);
    }
    batch.set(instanceId, record);
    if (!this.byAgentId.has(record.agentInstanceId)) {
      this.byAgentId.set(record.agentInstanceId, record);
    }
    return record;
  }

  resolveDetailed(meshKey: string): RegisteredAgentRecord | null {
    return this.detailedByMeshKey.get(meshKey) ?? null;
  }

  resolveInstanced(batchKey: string, instanceId: number): RegisteredAgentRecord | null {
    const batch = this.instancedByBatch.get(batchKey);
    if (!batch) return null;
    return batch.get(instanceId) ?? null;
  }

  resolveRaycasterHit(hit: RaycasterHitLike | null | undefined): RegisteredAgentRecord | null {
    if (!hit || !hit.object) return null;

    let cursor: HitObjectLike | null | undefined = hit.object;
    while (cursor) {
      const userData = cursor.userData;
      if (userData && typeof userData.atriumInstancedBatchKey === 'string') {
        if (typeof hit.instanceId !== 'number') {
          return null;
        }
        return this.resolveInstanced(userData.atriumInstancedBatchKey, hit.instanceId);
      }

      if (userData && typeof userData.atriumAgentMeshKey === 'string') {
        return this.resolveDetailed(userData.atriumAgentMeshKey);
      }

      if (typeof cursor.uuid === 'string' && this.detailedByMeshKey.has(cursor.uuid)) {
        return this.resolveDetailed(cursor.uuid);
      }

      cursor = cursor.parent ?? null;
    }

    return null;
  }

  getByAgentId(agentInstanceId: string): RegisteredAgentRecord | null {
    return this.byAgentId.get(agentInstanceId) ?? null;
  }

  getCounts(): {total: number; detailed: number; instanced: number} {
    let detailed = 0;
    let instanced = 0;
    for (const rec of this.byAgentId.values()) {
      if (rec.mode === 'detailed') detailed += 1;
      else instanced += 1;
    }
    return {
      total: this.byAgentId.size,
      detailed,
      instanced,
    };
  }

  clear(): void {
    this.detailedByMeshKey.clear();
    this.instancedByBatch.clear();
    this.byAgentId.clear();
  }
}
