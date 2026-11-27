'use strict';
let missionMapDrawing = false;
let missionDraft = [];
const missionMap = L.map('mission-map').setView([-29.7, -53.8], 16);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).on('tileerror', () => {
  p('mission-map-status').textContent = 'Fundo cartográfico indisponível. Verifique a internet; a área e o percurso continuam disponíveis.';
}).addTo(missionMap);
L.control.scale({imperial: false}).addTo(missionMap);
const missionAreaLayer = L.layerGroup().addTo(missionMap);
const missionRouteLayer = L.layerGroup().addTo(missionMap);
const missionLatLngs = points => points.map(([lon, lat]) => [lat, lon]);
new ResizeObserver(() => missionMap.invalidateSize()).observe(p('mission-map'));
function invalidateMissionMapPlan() {
  missionRouteLayer.clearLayers();
  p('mission-output').hidden = true;
}
function paintMissionArea(points) {
  missionAreaLayer.clearLayers();
  if (points.length) {
    L.polygon(missionLatLngs(points), {color: '#087f80', weight: 2}).addTo(missionAreaLayer);
    points.forEach((pt, i) => L.circleMarker(missionLatLngs([pt])[0], {
      radius: 5, color: '#087f80', fillOpacity: 1
    }).bindTooltip(`Vértice ${i + 1}`).addTo(missionAreaLayer));
  }
  p('mission-map-undo').disabled = !missionMapDrawing || !missionDraft.length;
  p('mission-map-finish').disabled = !missionMapDrawing || missionDraft.length < 3;
}
function showMissionPolygon() {
  missionMapDrawing = false;
  invalidateMissionMapPlan();
  paintMissionArea(missionPolygon || []);
  if (missionPolygon?.length) missionMap.fitBounds(L.latLngBounds(missionLatLngs(missionPolygon)), {padding: [24, 24], maxZoom: 18});
}
function resetMissionMap() {
  missionMapDrawing = false;
  missionDraft = [];
  invalidateMissionMapPlan();
  paintMissionArea([]);
  p('mission-map-status').textContent = 'Área redefinida. Desenhe outra área ou use o retângulo dos campos abaixo.';
}
function renderMissionMap(plan) {
  missionRouteLayer.clearLayers();
  paintMissionArea(plan.study_area || []);
  const route = missionLatLngs(plan.waypoints || []);
  if (route.length) {
    L.polyline(route, {color: '#157fba', weight: 2}).addTo(missionRouteLayer);
    [0, route.length - 1].forEach((i, index) => L.circleMarker(route[i], {
      radius: 7, color: index ? '#b43d2a' : '#0f8a4b', fillOpacity: 1
    }).bindTooltip(index ? 'Fim' : 'Início').addTo(missionRouteLayer));
  }
  (plan.photo_points || []).forEach((pt, i) => L.circleMarker(missionLatLngs([pt])[0], {
    radius: 3, color: '#18334b', weight: 1, fillOpacity: 0.8
  }).bindTooltip(`Foto ${i + 1}`).addTo(missionRouteLayer));
  const bounds = [...(plan.study_area || []), ...(plan.waypoints || [])];
  if (bounds.length) missionMap.fitBounds(L.latLngBounds(missionLatLngs(bounds)), {padding: [24, 24], maxZoom: 18});
  p('mission-map-status').textContent = 'Plano calculado. Amplie o mapa para revisar cada ponto de fotografia.';
}
p('mission-map-center').addEventListener('click', () => {
  const lat = Number(p('mission-lat').value), lon = Number(p('mission-lon').value);
  if (!p('mission-lat').value || !p('mission-lon').value || !Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 85 || Math.abs(lon) > 180) {
    p('mission-map-status').textContent = 'Informe latitude e longitude válidas nos campos do centro.';
    return;
  }
  missionMap.setView([lat, lon], 17);
});
p('mission-map-draw').addEventListener('click', () => {
  missionMapDrawing = true;
  missionDraft = [];
  invalidateMissionMapPlan();
  paintMissionArea([]);
  p('mission-map-status').textContent = 'Clique nos vértices em ordem ao redor da área convexa. Depois clique em Concluir área. A área anterior só será substituída ao concluir.';
});
missionMap.on('click', event => {
  if (!missionMapDrawing) return;
  missionDraft.push([event.latlng.lng, event.latlng.lat]);
  paintMissionArea(missionDraft);
  p('mission-map-status').textContent = `${missionDraft.length} vértices marcados. Marque pelo menos 3 e conclua a área.`;
});
p('mission-map-undo').addEventListener('click', () => {
  missionDraft.pop();
  paintMissionArea(missionDraft);
});
p('mission-map-finish').addEventListener('click', () => {
  if (missionDraft.length < 3) return;
  missionPolygon = missionDraft.map(pt => [...pt]);
  showMissionPolygon();
  p('mission-clear-polygon').hidden = false;
  p('mission-map-status').textContent = 'Área delimitada. Revise altura, sobreposição e velocidade e clique em Gerar plano de voo.';
});
p('mission-form').addEventListener('input', invalidateMissionMapPlan);
p('mission-form').addEventListener('change', invalidateMissionMapPlan);

let missionSuggestedLocation = null;
let missionLocationSerial = 0;
async function suggestMissionLocation(apply = false) {
  const serial = ++missionLocationSerial;
  const initialCenter = [p('mission-lat').value, p('mission-lon').value];
  const project = p('planning-project').value || p('project').value;
  if (!project) return;
  missionSuggestedLocation = null;
  try {
    const result = await api('flight-plan/location', toolArguments('planning', {project}));
    if (serial !== missionLocationSerial) return;
    missionSuggestedLocation = result.location;
    if (!result.location) {
      p('mission-map-status').textContent = 'Pasta sem localização identificada em GeoJSON, KML ou nas primeiras 8 fotos. Informe o centro manualmente.';
      return;
    }
    const hint = result.location;
    if (!apply && (missionPolygon || missionMapDrawing || !p('mission-output').hidden || initialCenter[0] !== p('mission-lat').value || initialCenter[1] !== p('mission-lon').value)) {
      p('mission-map-status').textContent = `Localização disponível em ${hint.source}. Use Sugerir localização pela pasta para centralizar sem alterar a área.`;
      return;
    }
    p('mission-lat').value = hint.center.lat.toFixed(7);
    p('mission-lon').value = hint.center.lon.toFixed(7);
    if (!missionPolygon && !missionMapDrawing) invalidateMissionMapPlan();
    if (hint.bounds && hint.bounds[0][0] !== hint.bounds[1][0] && hint.bounds[0][1] !== hint.bounds[1][1]) {
      missionMap.fitBounds(hint.bounds, {padding: [30, 30], maxZoom: 18});
    } else missionMap.setView([hint.center.lat, hint.center.lon], 17);
    p('mission-map-status').textContent = `Localização sugerida por ${hint.source}. Revise no mapa e delimite a área de caracterização; os dados não definem o limite do voo.`;
  } catch (error) {
    if (serial === missionLocationSerial) p('mission-map-status').textContent = 'Não foi possível sugerir localização: ' + error.message;
  }
}
p('mission-map-project').addEventListener('click', () => suggestMissionLocation(true));

function locateControllerReference() {
  const location = missionControllerModel?.location;
  if (!location || !Number.isFinite(location.lat) || !Number.isFinite(location.lon)) return;
  // Only move the viewport: never modify center fields, polygon or route layers.
  ++missionLocationSerial;
  missionMap.setView([location.lat, location.lon], 17);
  p('mission-map-status').textContent = 'Mapa localizado pelo ponto de referência do RC 2. Esse ponto não foi adicionado à área nem à rota. Desenhe a área desejada no mapa.';
}
