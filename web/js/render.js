'use strict';
const head = function head(title, desc, actions = '') {
    return `<div class="head"><div><h1>${safe(title)}</h1><p class="subheading">${safe(desc)}</p></div>${actions ? `<div class="head-actions">${actions}</div>` : ''}</div>`;
}
const button = function button(action, label, kind = 'secondary', attrs = '') { return `<button type="button" class="btn ${kind}" data-action="${safe(action)}" ${attrs}>${safe(label)}</button>`; }
// Shared tables preserve the accessible region and each screen's responsive CSS classes.
const table = (headers, rows, options = {}) => {
    const {label = '', classes = '', wrapper = 'table-scroll'} = options;
    return `<div class="${wrapper}" ${label ? `tabindex="0" role="region" aria-label="${safe(label)}"` : ''}><table${classes ? ` class="${classes}"` : ''}><thead><tr>${headers.map(h=>`<th>${safe(h)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
};
// Tampilkan provenance dataset dan keterbatasan penyimpanan; status simulasi tidak berarti hasil survei nyata.
const banner = function banner() {
    let text = mode() === 'synthetic' ? 'Nilai lokasi dan bobot pakar dibuat untuk menguji aplikasi, bukan hasil survei Jatinangor.' :
        mode() === 'field' ? 'Input berasal dari pengguna; kelayakan teknis dan verifikasi oleh ahli belum dilakukan.' :
            'Belum ada pengukuran. Buat skenario uji atau mulai mengisi data lapangan.';
    if(state.storage==='ephemeral')text+=' Penyimpanan demo sementara; data dapat hilang saat instance diganti. Unduh ekspor sebelum menutup sesi.';
    return `<div class="mode-banner ${mode() === 'field' ? 'field' : mode() === 'empty' ? 'empty' : ''}" role="note"><div><b>${mode() === 'synthetic' ? 'Skenario pengujian aktif' : mode() === 'field' ? 'Data penelitian aktif' : 'Data belum diisi'}</b><span>${text}</span></div></div>`;
}
// Render ulang halaman dari state yang sama. Bersihkan instance peta, event, dan timer sebelum mengganti DOM.
const render = function render() {
    if (!state)
        return;
    if (!cById(selectedCandidate)) selectedCandidate=state.candidates[0]?.id;
    if (mapInstance) {
        try {
            // Stop running pan/zoom animations first; removing a map mid-animation
            // makes Leaflet throw "_leaflet_pos" from its pending animation frame.
            mapInstance.stop();
            mapInstance.off();
            mapInstance.remove();
        }
        catch { }
        mapInstance = null;
        activeBasemap = null;
        vectorAttribution = false;
        if(mapLoadTimer){clearTimeout(mapLoadTimer);mapLoadTimer=null;}
    }
    document.title = `${TITLES[screen]} — JPO Decision Lab`;
    document.querySelectorAll('[data-screen]').forEach(el => el.classList.toggle('active', el.dataset.screen === screen));
    document.querySelectorAll('.sidebar nav [data-screen]').forEach(el => {
        if(el.dataset.screen===screen)el.setAttribute('aria-current','page');
        else el.removeAttribute('aria-current');
    });
    byId('api-status').textContent = 'Server tersambung';
    byId('api-status').className = 'connection online';
    const routes = { overview, measurements, weights, ranking, observations, audit };
    view.innerHTML = routes[screen]();
    if (screen === 'overview')
        requestAnimationFrame(initMap);

}
// Ambil ring luar kecamatan dari GeoJSON sumber; bukan koordinat hasil survei JPO.
