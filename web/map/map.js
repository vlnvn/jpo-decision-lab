'use strict';
const districtRing = function districtRing() {
    const f = geography?.features?.find(x => x.properties?.code === '32.11.15');
    const ring = f?.geometry?.type === 'Polygon' ? f.geometry.coordinates?.[0] : null;
    return Array.isArray(ring) && ring.length >= 4 ? ring : null;
}
// Ray casting di client untuk respons cepat ketika memilih titik; verifikasi otoritatif tetap pada backend.py.
const insideDistrict = function insideDistrict(lat, lng) {
    const pts = districtRing();
    if (!pts) return false;
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
        const [xi, yi] = pts[i], [xj, yj] = pts[j];
        if ((yi > lat) !== (yj > lat) && lng < (xj - xi) * (lat - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
}
// Fallback SVG memakai geometri dan landmark bersumber, bukan menggambar jaringan jalan fiktif.
const renderBoundaryIllustration = function renderBoundaryIllustration() {
    const el=byId('map-underlay');
    if(!el)return;
    const pts=districtRing();
    if(!pts){el.innerHTML='<div class="map-no-geometry">Batas administratif tidak tersedia.</div>';return;}
    const width=Math.max(280,el.clientWidth||1050), height=Math.max(280,el.clientHeight||650);
    const wide=window.innerWidth>1020;
    const usable=wide?Math.max(340,width-385):width;
    const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
    const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
    const midX=(minX+maxX)/2, midY=(minY+maxY)/2;
    // Koreksi skala bujur dengan cos(lintang tengah) untuk pratinjau lokal; bukan proyeksi GIS untuk mengukur jarak.
    const latScale=Math.cos(midY*Math.PI/180);
    const scale=Math.min(usable*.71/((maxX-minX)*latScale),height*.79/(maxY-minY));
    const cx=wide?usable*.52:width*.5,cy=height*.52;
    const project=([lon,lat])=>[cx+(lon-midX)*latScale*scale,cy-(lat-midY)*scale];
    const path=pts.map((p,i)=>(i?'L':'M')+project(p).map(v=>v.toFixed(2)).join(' ')).join(' ')+' Z';
    const offsets={A1:[41,-25],A2:[54,44],A3:[-35,-39],A4:[-48,29]};
    const labels=areaReferences().map(ref=>{
        const [x,y]=project([ref.longitude,ref.latitude]);
        const [dx,dy]=offsets[ref.candidate_id]||[0,-26];
        const active=ref.candidate_id===selectedCandidate;
        const left=dx<0;
        return `<g class="reference-fallback ${active?'active':''}" transform="translate(${x.toFixed(2)} ${y.toFixed(2)})" aria-label="Referensi area ${safe(ref.candidate_id)}: ${safe(ref.label)}">
            <circle r="3.6" fill="#2d5386" stroke="white" stroke-width="1.6"/>
            <line x1="0" y1="0" x2="${dx}" y2="${dy}" stroke="#5c708e" stroke-width="1.4"/>
            <g transform="translate(${dx},${dy})"><circle r="20" class="fallback-halo"/><circle r="14" class="fallback-dot"/><text y="4" text-anchor="middle" class="fallback-number">${safe(ref.candidate_id)}</text>
            <text x="${left?-23:23}" y="4" text-anchor="${left?'end':'start'}" class="fallback-label">${safe(ref.label)}</text></g>
        </g>`;
    }).join('');
    el.innerHTML=`<svg class="district-illustration" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Batas rinci Jatinangor dan titik referensi landmark dari sumber publik. Jalan dan bangunan tidak digambar dalam mode offline.">
        <rect width="${width}" height="${height}" fill="#eef1f5"/>
        <path d="${path}" fill="#edf2ff" stroke="#fff" stroke-width="8" stroke-linejoin="round"/>
        <path d="${path}" fill="none" stroke="#2d5bd3" stroke-width="2.2" stroke-linejoin="round"/>
        <g transform="translate(${cx} ${cy-76})" text-anchor="middle"><text class="district-fallback-name">JATINANGOR</text><text class="district-fallback-subtitle" y="19">12 DESA · KABUPATEN SUMEDANG</text></g>
        ${labels}
    </svg>`;
}
// Konversi GeoJSON [lon,lat] menjadi Leaflet [lat,lon]; padding desktop menyediakan ruang bagi panel kandidat.
const focusDistrict = function focusDistrict() {
    const ring=districtRing();
    if (!mapInstance || !ring || !window.L) return;
    const bounds=window.L.latLngBounds(ring.map(([lon,lat])=>[lat,lon]));
    const isDesktop=window.innerWidth>=1080;
    mapInstance.fitBounds(bounds.pad(.12),{animate:true,maxZoom:14,paddingTopLeft:isDesktop?[40,32]:[22,24],paddingBottomRight:isDesktop?[390,32]:[22,24]});
}
const addDistrictMask = function addDistrictMask() {
    if (!mapInstance || !window.L || !districtRing()) return;
    const L=window.L, ring=districtRing().map(([lon,lat])=>[lat,lon]);
    // Leaflet polygon: the second ring is a hole, preserving full color INSIDE Jatinangor.
    const outer=[[-20,90],[-20,135],[12,135],[12,90]];
    boundaryMask=L.polygon([outer,ring],{stroke:false,fillColor:'#566577',fillOpacity:mapMasked ? .43 : .08,interactive:false,fillRule:'evenodd',pane:'overlayPane'}).addTo(mapInstance);
    L.polyline(ring,{color:'#ffffff',weight:8,opacity:.98,interactive:false}).addTo(mapInstance);
    L.polygon(ring,{color:'#275bdf',weight:3,opacity:1,fillColor:'#4b7be5',fillOpacity:.09,interactive:false}).addTo(mapInstance);
    focusDistrict();
}
const basemapStatus = function basemapStatus(message, level = '') {
    const el=byId('basemap-status');
    if (el) { el.textContent=message;el.dataset.level=level; }
}
const activateBasemap = () => {
    byId('map-stage')?.classList.add('has-basemap');
    basemapStatus('Peta jalan tersambung', 'online');
};
// Only the active layer can change status; ignore callbacks from a replaced map.
const monitorBasemap = (layer, emitter, load, error, onError, onTimeout, delay, limit = 1) => {
    let loaded = false, errors = 0;
    const pending = () => activeBasemap === layer && !loaded;
    emitter?.on(load, () => { if (pending()) { loaded = true; activateBasemap(); } });
    emitter?.on(error, () => { if (pending() && ++errors >= limit) onError(); });
    mapLoadTimer = setTimeout(() => { if (pending()) onTimeout(); }, delay);
};
// Urutan degradasi: vector OpenFreeMap, raster OSM, kemudian outline lokal jika tile tidak tersedia.
const clearBasemap = function clearBasemap() {
    if(mapLoadTimer){clearTimeout(mapLoadTimer);mapLoadTimer=null;}
    if(activeBasemap){try{mapInstance.removeLayer(activeBasemap);}catch{}activeBasemap=null;}
    if(vectorAttribution){mapInstance.attributionControl.removeAttribution('&copy; OpenFreeMap / OpenMapTiles / OpenStreetMap contributors');vectorAttribution=false;}
}
const addBasemap = function addBasemap() {
    if(!mapInstance || !window.L)return;
    const L=window.L;
    const useVector=mapStyle==='vector' && typeof L.maplibreGL==='function';
    clearBasemap();
    byId('map-stage')?.classList.remove('has-basemap');
    basemapStatus('Memuat detail jalan…');
    if(useVector){
        try{
            const vector=L.maplibreGL({style:'https://tiles.openfreemap.org/styles/positron'});
            activeBasemap=vector.addTo(mapInstance);
            mapInstance.attributionControl.addAttribution('&copy; OpenFreeMap / OpenMapTiles / OpenStreetMap contributors');
            vectorAttribution=true;
            monitorBasemap(vector, vector.getMaplibreMap(), 'load', 'error',
                () => fallbackToStreets('Layanan peta minimal tidak tersedia. Menggunakan peta jalan.'),
                () => fallbackToStreets('Peta minimal lambat merespons. Beralih ke peta jalan.'), 9000);
        }catch(e){fallbackToStreets('Peta minimal tidak dapat dijalankan. Menggunakan peta jalan.');}
    }else{
        fallbackToStreets(mapStyle==='vector' ? 'Mode minimal memerlukan WebGL. Menggunakan peta jalan.' : 'Memuat peta jalan OpenStreetMap.');
    }
}
// Jika tile raster juga gagal, pertahankan ilustrasi batas lokal dan tampilkan status offline.
const fallbackToStreets = function fallbackToStreets(reason) {
    if(!mapInstance || !window.L)return;
    clearBasemap();
    basemapStatus(reason);
    const L=window.L;
    const raster=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
        maxZoom:19,crossOrigin:true,
        attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>'
    });
    activeBasemap=raster;
    monitorBasemap(raster, raster, 'tileload', 'tileerror',
        () => basemapStatus('Peta jalan tidak dapat dimuat. Tersedia pratinjau batas wilayah.', 'offline'),
        () => basemapStatus('Peta jalan belum tersambung. Periksa koneksi internet.', 'offline'), 8000, 3);
    raster.addTo(mapInstance);
}
const highlightCandidate = function highlightCandidate(id) {
    selectedCandidate = id;
    document.querySelectorAll('[data-candidate-row]').forEach(el=>el.classList.toggle('selected',el.dataset.candidateRow===id));
    document.querySelectorAll('.reference-marker').forEach(el=>el.classList.toggle('selected',el.textContent===id));
}
const initMap = function initMap() {
    const target=byId('map');
    if(!target) return;
    renderBoundaryIllustration();
    byId('map-stage')?.classList.toggle('map-bright', !mapMasked);
    if(!districtRing()) {basemapStatus('Geometri wilayah tidak tersedia.', 'offline');return;}
    if(!window.L) {
        target.setAttribute('aria-label','Pratinjau batas wilayah; layanan peta jalan tidak tersedia.');
        target.style.pointerEvents='none';
        basemapStatus('Peta jalan membutuhkan koneksi internet; batas kecamatan tetap tersedia.', 'offline');
        return;
    }
    const L=window.L;
    mapInstance=L.map(target,{scrollWheelZoom:false,zoomControl:false,attributionControl:true,preferCanvas:false,minZoom:10}).setView([-6.929,107.774],13);
    L.control.zoom({position:'bottomleft'}).addTo(mapInstance);
    addBasemap();
    addDistrictMask();
    // Reference-area markers are public landmarks and are never stored as surveyed JPO points.
    areaReferences().forEach(ref=>{
        if(!Number.isFinite(ref.latitude)||!Number.isFinite(ref.longitude)||!insideDistrict(ref.latitude,ref.longitude))return;
        const offsets={A1:[27,-25],A2:[34,27],A3:[-25,-24],A4:[-28,25]};
        const [dx,dy]=offsets[ref.candidate_id]||[0,0];
        const markerHTML=`<span class="reference-origin"></span><svg aria-hidden="true" class="reference-tether" viewBox="0 0 104 104"><line x1="52" y1="52" x2="${52+dx}" y2="${52+dy}"/></svg><span class="reference-marker ${ref.candidate_id===selectedCandidate?'selected':''}" style="left:${34+dx}px;top:${34+dy}px">${safe(ref.candidate_id)}</span>`;
        const marker=L.marker([ref.latitude,ref.longitude],{
            icon:L.divIcon({className:'reference-marker-wrap',html:markerHTML,iconSize:[104,104],iconAnchor:[52,52]}),
            zIndexOffset:100
        }).addTo(mapInstance);
        const source=`<a href="${safe(ref.source)}" target="_blank" rel="noopener noreferrer">Lihat sumber koordinat landmark</a>`;
        marker.bindPopup(`<div class="landmark-popup"><strong>${safe(ref.candidate_id)} · ${safe(ref.label)}</strong><p>${safe(ref.precision)}. ${safe(ref.method)}</p>${source}</div>`);
        marker.on('click', () => highlightCandidate(ref.candidate_id));
    });
    // Marker crossing hanya dibuat dari koordinat yang ditandai terverifikasi di database, terpisah dari landmark.
    const verified=state.candidates.filter(c=>c.coordinate_verified&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude));
    verified.forEach(c=>{
        const marker=L.marker([c.latitude,c.longitude],{icon:L.divIcon({className:'map-marker-wrap',html:`<span class="map-pin" data-label="${safe(c.id)}"></span>`,iconSize:[45,43],iconAnchor:[22,42]})}).addTo(mapInstance);
        marker.bindPopup(`<div class="map-popup-title">${safe(c.label)}</div><div class="map-popup-source">${safe(c.coordinate_source)}</div>`);
        marker.on('click',()=>{activePinCandidate=null;selectedCandidate=c.id;});
    });
    mapInstance.on('click', e=>{
        if(!activePinCandidate) return;
        if(!insideDistrict(e.latlng.lat,e.latlng.lng)){
            toast('Titik berada di luar batas visual Jatinangor. Pilih area di dalam kecamatan, atau verifikasi geometri terlebih dahulu.',true);
            return;
        }
        const candidate=activePinCandidate;activePinCandidate=null;
        byId('map-stage')?.classList.remove('map-picking');
        openCandidate(candidate,e.latlng.lat,e.latlng.lng);
    });
}

// Map-specific actions live beside the geometry and map lifecycle, not the global event dispatcher.
const startPicking = id => {
    if (!window.L || !districtRing()) return toast('Pemilihan lewat peta memerlukan Leaflet dan geometri kecamatan. Isi koordinat manual setelah verifikasi sumber.', true);
    if (!cById(id)) return;
    close();
    screen = 'overview';
    activePinCandidate = id;
    render();
    byId('map-stage')?.classList.add('map-picking');
    toast('Pilih titik penyeberangan di dalam Jatinangor. Hasilnya masih draf sampai sumber koordinat dikonfirmasi.');
};
const inspectCandidate = id => {
    const c = cById(id);
    if (!c) return;
    highlightCandidate(id);
    renderBoundaryIllustration();
    const point = c.coordinate_verified && Number.isFinite(c.latitude) && Number.isFinite(c.longitude) ? c : referenceFor(id);
    if (mapInstance && point) mapInstance.flyTo([point.latitude,point.longitude], Math.max(mapInstance.getZoom(),15), {duration:0.7});
    else toast('Koordinat belum tersedia. Referensi landmark bukan titik penyeberangan.');
};
const setMapStyle = style => {
    mapStyle = style === 'streets' ? 'streets' : 'vector';
    document.querySelectorAll('[data-action="map-style"]').forEach(el => el.setAttribute('aria-pressed', String(el.dataset.style === mapStyle)));
    addBasemap();
};
const toggleMask = () => {
    mapMasked = !mapMasked;
    boundaryMask?.setStyle({fillOpacity:mapMasked ? .43 : .08});
    const el = byId('toggle-mask');
    if (el) {
        el.textContent = mapMasked ? 'Redupkan luar' : 'Tampilkan luar';
        el.setAttribute('aria-pressed',String(mapMasked));
    }
    byId('map-stage')?.classList.toggle('map-bright', !mapMasked);
};
