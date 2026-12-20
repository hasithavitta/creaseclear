/**
 * Centralized ground_id → metadata lookup.
 *
 * Only ground information verified in the repository is included:
 *   - backend/tests/test_weighting.py        → g-wankhede
 *   - backend/tests/test_freshness_and_disagreement.py → g-chinnaswamy
 * Unknown ground_ids fall back to displaying the raw id (see `getGroundMeta`).
 */

export interface GroundMeta {
  name: string;
  city: string;
  latitude: number;
  longitude: number;
}

const GROUND_METADATA: Record<string, GroundMeta> = {
  "g-wankhede": {
    name: "Wankhede Stadium",
    city: "Mumbai",
    latitude: 18.9389,
    longitude: 72.8258,
  },
  "g-chinnaswamy": {
    name: "M. Chinnaswamy Stadium",
    city: "Bengaluru",
    latitude: 12.9788,
    longitude: 77.5996,
  },
};

export function getGroundMeta(groundId: string): GroundMeta {
  return (
    GROUND_METADATA[groundId] ?? {
      name: groundId,
      city: "",
      latitude: NaN,
      longitude: NaN,
    }
  );
}

export function getGroundDisplayName(groundId: string): string {
  return getGroundMeta(groundId).name;
}

export function listKnownGroundIds(): string[] {
  return Object.keys(GROUND_METADATA);
}
