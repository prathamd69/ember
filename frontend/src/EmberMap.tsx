import L from 'leaflet'
import { MapContainer, TileLayer, Marker, Tooltip, Polyline } from 'react-leaflet'
import type { Board } from './types'
const icon = (shelter: boolean, sel: boolean, n: number) =>
  L.divIcon({
    className: '',
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `<div style="width:34px;height:34px;display:grid;place-items:center;font-weight:700;border:${sel ? 5 : 2}px solid #14232E;border-radius:${shelter ? '50%' : '6px'};background:${n === 0 ? '#9AA9B2' : shelter ? '#F2A541' : '#0F5C63'};color:${shelter && n > 0 ? '#14232E' : '#fff'}">${shelter ? 'S' : 'P'}</div>`,
  })
export default function EmberMap({
  board,
  selected,
  onSelect,
  route,
}: {
  board: Board
  route?: [number, number][]
  selected?: string
  onSelect?: (id: string) => void
}) {
  const { region, sites, stock, needs } = board
  return (
    <div className="h-72 sm:h-96">
      <MapContainer
        center={[region.center.lat, region.center.lon]}
        zoom={region.zoom}
        scrollWheelZoom
      >
        <TileLayer
          attribution="&copy; OpenStreetMap contributors"
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {route && (
          <Polyline
            positions={route}
            pathOptions={{ color: '#14232E', weight: 4, dashArray: '8 8' }}
          />
        )}
        {sites.map((s) => {
          const shelter = s.type === 'SHELTER'
          const n = shelter
            ? needs
                .filter((x) => x.shelter_id === s.site_id)
                .reduce((a, x) => a + x.need_remaining, 0)
            : stock.filter((x) => x.point_id === s.site_id).reduce((a, x) => a + x.available, 0)
          return (
            <Marker
              key={s.site_id + n + (selected === s.site_id)}
              position={[s.lat, s.lon]}
              icon={icon(shelter, selected === s.site_id, n)}
              eventHandlers={{ click: () => onSelect?.(s.site_id) }}
            >
              <Tooltip>
                {s.name}: {shelter ? `needs ${n} items` : `${n} items in stock`}
              </Tooltip>
            </Marker>
          )
        })}
      </MapContainer>
    </div>
  )
}
export const Legend = () => (
  <p className="text-sm">
    S in an amber circle = shelter with open needs. P in a teal square = collection point with
    stock. Grey = nothing open. A thick outline marks your selection.
  </p>
)
