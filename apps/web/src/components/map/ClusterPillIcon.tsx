import L from 'leaflet';
import { PARCEL_TYPE_COLORS, ParcelType } from '../../lib/parcelType';

/**
 * Custom `iconCreateFunction` for react-leaflet-cluster's
 * <MarkerClusterGroup>, replacing the library's default gray/yellow/
 * orange bubble with a rounded pill colored by the cluster's dominant
 * parcel type. Reads each child marker's `parcelType` — a non-standard
 * property stashed on the Leaflet icon options by createParcelDivIcon
 * (map/parcelIcons.ts) — since Leaflet's MarkerCluster doesn't carry
 * arbitrary app data on its own; this is the standard workaround for
 * that gap rather than a hack specific to this codebase.
 */
export function createClusterPillIcon(cluster: L.MarkerCluster): L.DivIcon {
  const children = cluster.getAllChildMarkers();
  const counts: Record<ParcelType, number> = { residential: 0, commercial: 0, landbank: 0, distressed: 0 };

  for (const marker of children) {
    const icon = marker.options.icon as (L.DivIcon & { options: { parcelType?: ParcelType } }) | undefined;
    const type = icon?.options?.parcelType;
    if (type && type in counts) counts[type] += 1;
  }

  const priority: ParcelType[] = ['distressed', 'landbank', 'commercial', 'residential'];
  let dominant: ParcelType = 'residential';
  let best = -1;
  for (const type of priority) {
    if (counts[type] > best) {
      dominant = type;
      best = counts[type];
    }
  }

  const color = PARCEL_TYPE_COLORS[dominant];
  const count = cluster.getChildCount();

  return L.divIcon({
    html: `<div class="parcel-cluster-pill" style="background:${color}">${count}</div>`,
    className: '',
    iconSize: L.point(36, 24, true),
  });
}
