'use strict';
const confirmAction = (message, action) => window.confirm(message) && action();
const onAction = async function onAction(event) {
    const target = event.target.closest('[data-action], [data-screen]');
    if (!target) return;
    if (target.dataset.screen) {
        screen = target.dataset.screen;
        render();
        window.scrollTo(0, 0);
        return;
    }
    const {action, id, code, style, expert, level} = target.dataset;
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
        'clear': () => confirmAction('Hapus semua pengukuran, bobot, observasi, dan hasil dalam workspace lokal ini? Unduh JSON lebih dahulu bila diperlukan.', () => mutate('/workspace/clear','POST',{confirm:'CLEAR_ALL_RESEARCH_DATA'},'Workspace dikosongkan.')),
        'select-candidate': () => { selectedCandidate = id; render(); },
        'start-pick': () => startPicking(id),
        'inspect-candidate': () => inspectCandidate(id),
        'map-style': () => setMapStyle(style),
        'toggle-mask': toggleMask,
        'pick-matrix': () => { selectedExpert = Number(expert); selectedLevel = level; render(); },
        'remove-expert': () => {
            const person = state.experts.find(x => x.id === Number(id));
            if (person) return confirmAction(`Hapus penilai "${person.name}" beserta seluruh perbandingannya? Tindakan ini tercatat di riwayat.`,
                () => mutate(`/experts/${person.id}`, 'DELETE', null, 'Penilai dihapus.'));
        }
    };
    if (Object.hasOwn(handlers, action)) return handlers[action]();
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
modal.addEventListener('click', event => { if (event.target === modal) close(); });
byId('export-global').addEventListener('click', download);
byId('help-guide').addEventListener('click', openGuide);
