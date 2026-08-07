import L from 'leaflet';
import { PARCEL_TYPE_COLORS, ParcelType } from '../../lib/parcelType';

/**
 * Small colored dot per individual parcel marker, matching the parcel-type
 * palette. The `parcelType` field on the returned icon's options isn't a
 * real Leaflet option — it's how ClusterPillIcon.tsx reads back each
 * child marker's category to pick the cluster's dominant color (Leaflet
 * doesn't otherwise expose a way to attach app data to a marker that
 * `iconCreateFunction` can read).
 */
export function createParcelDivIcon(type: ParcelType): L.DivIcon & { options: { parcelType: ParcelType } } {
  const color = PARCEL_TYPE_COLORS[type];
  const icon = L.divIcon({
    html: `<div class="parcel-marker-dot" style="background:${color}"></div>`,
    className: '',
    iconSize: L.point(14, 14, true),
  }) as L.DivIcon & { options: { parcelType: ParcelType } };
  icon.options.parcelType = type;
  return icon;
}
