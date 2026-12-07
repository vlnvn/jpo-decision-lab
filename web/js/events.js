'use strict';
const confirmAction = async function confirmAction(message, action) {
    if (window.confirm(message)) return action();
}
const onAction = async function onAction(event) {
    const target = event.target.closest('[data-action], [data-screen]');
    if (!target)
        return;
    if (target.dataset.screen) {
        screen = target.dataset.screen;
        render();
        window.scrollTo(0, 0);
        return;
    }
    const action = target.dataset.action, {id, code} = target.dataset;
    const handlers = {
        'manage-candidates': openCandidateManager, 'manage-criteria': openCriteriaManager,
        'import-csv': openCSVImport, 'edit-candidate': () => openCandidate(id),
        'edit-measurement': () => openMeasurement(id, code),
        'open-demo': openDemo, 'close-modal': close, 'add-expert': openAddExpert,
        'focus-region': focusDistrict, 'save-judgments': saveJudgments,
        'run-ranking': () => mutate('/rankings','POST',{},'Perhitungan dan snapshot disimpan.'),
        'apply-observation': () => mutate(`/observations/${id}/apply`,'POST',{},'Nilai diperbarui; jalankan TOPSIS kembali untuk membandingkan.'),
        'export': download, 'export-csv': downloadCSV,
        'go-demo': () => { close(); openDemo(); },
        'delete-candidate': () => confirmAction('Hapus kandidat beserta pengukuran dan observasinya?', async () => {
            if (await mutate(`/candidates/${encodeURIComponent(id)}`,'DELETE',null,'Kandidat dihapus.')) openCandidateManager();
        }),
        'delete-criterion': () => confirmAction('Hapus indikator ini dari konfigurasi aktif?', () => saveCriteria(state.criteria.filter(c=>c.code!==code))),
        'restore-criteria': () => state.paper_criteria && confirmAction('Pulihkan seluruh definisi asli paper?', () => saveCriteria(state.paper_criteria)),
        'clear': () => confirmAction('Hapus semua pengukuran, bobot, observasi, dan hasil dalam workspace lokal ini? Unduh JSON lebih dahulu bila diperlukan.', () => mutate('/workspace/clear','POST',{confirm:'CLEAR_ALL_RESEARCH_DATA'},'Workspace dikosongkan.'))
    };
    if (Object.hasOwn(handlers, action)) return handlers[action]();
    if (action === 'select-candidate') {
        selectedCandidate = target.dataset.id;
        render();
    }
    else if(action === 'start-pick') {
        if(!window.L || !districtRing()) { toast('Pemilihan lewat peta memerlukan Leaflet dan geometri kecamatan. Isi koordinat manual setelah verifikasi sumber.',true);return; }
        const id=target.dataset.id;
        if(!cById(id)) return;
        close();screen='overview';activePinCandidate=id;render();
        byId('map-stage')?.classList.add('map-picking');
        toast('Pilih titik penyeberangan di dalam Jatinangor. Hasilnya masih draf sampai sumber koordinat dikonfirmasi.');
    }
    else if (action === 'inspect-candidate') {
        const c=cById(target.dataset.id);
        if(!c)return;
        highlightCandidate(c.id);
        const ref=referenceFor(c.id);
        renderBoundaryIllustration();
        if(mapInstance&&c.coordinate_verified&&Number.isFinite(c.latitude)&&Number.isFinite(c.longitude))mapInstance.flyTo([c.latitude,c.longitude],Math.max(mapInstance.getZoom(),15),{duration:0.7});
        else if(mapInstance&&ref)mapInstance.flyTo([ref.latitude,ref.longitude],Math.max(mapInstance.getZoom(),15),{duration:0.7});
        else toast('Koordinat belum tersedia. Referensi landmark bukan titik penyeberangan.');
    }
    else if (action === 'map-style') {
        mapStyle=target.dataset.style==='streets'?'streets':'vector';
        document.querySelectorAll('[data-action="map-style"]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.style===mapStyle)));
        addBasemap();
    }
    else if (action === 'toggle-mask') {
        mapMasked = !mapMasked;
        if (boundaryMask) boundaryMask.setStyle({fillOpacity:mapMasked ? .43 : .08});
        const el=byId('toggle-mask');
        if(el){el.textContent=mapMasked?'Redupkan luar':'Tampilkan luar';el.setAttribute('aria-pressed',String(mapMasked));}
        byId('map-stage')?.classList.toggle('map-bright', !mapMasked);
    }
    else if (action === 'pick-matrix') {
        selectedExpert = Number(target.dataset.expert);
        selectedLevel = target.dataset.level;
        render();
    }
    else if (action === 'remove-expert') {
        const e = state.experts.find(x => x.id === Number(target.dataset.id));
        if (e && window.confirm(`Hapus penilai "${e.name}" beserta seluruh perbandingannya? Tindakan ini tercatat di riwayat.`))
            await mutate(`/experts/${e.id}`, 'DELETE', null, 'Penilai dihapus.');
    }
}
document.addEventListener('click', onAction);
view.addEventListener('change', event => {
    const { id, value } = event.target;
    if (id === 'expert') selectedExpert = value === '' ? null : Number(value);
    else if (id === 'level') selectedLevel = value;
    else return;
    render();
});
view.addEventListener('submit', event => {
    if (event.target.id === 'observation-form') saveObservation(event);
});
modal.addEventListener('click', event => { if (event.target === modal)
    close(); });
byId('export-global').addEventListener('click', download);
byId('help-guide').addEventListener('click', openGuide);
// Workspace dan geometri diminta paralel. Workspace wajib berhasil; kegagalan peta tidak menghalangi analisis data.
