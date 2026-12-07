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
