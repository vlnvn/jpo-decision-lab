import csv, io
from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response
from server.database import DB, now
from server.snapshot import payload
ROOT = Path(__file__).resolve().parents[2]
router = APIRouter()
def csv_measurements(rows, candidates, criteria):
    """CSV export of the current SQLite workspace, with each row's actual provenance."""
    names={c['id']:c['label'] for c in candidates}
    info={c['code']:c for c in criteria}
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\n')
    def safe_spreadsheet_text(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
    writer.writerow(['candidate_id','candidate_label','criterion_code','criterion_label',
                    'value','unit','direction','origin','checked','source','period'])
    for row in rows:
        detail=info[row['code']]
        writer.writerow([row['candidate_id'],safe_spreadsheet_text(names[row['candidate_id']]),row['code'],safe_spreadsheet_text(detail['label']),
                         row['value'],detail['unit'],detail['direction'],row['origin'],
                         int(row['checked']),safe_spreadsheet_text(row['source']),safe_spreadsheet_text(row['period'])])
    return out.getvalue()
@router.get('/api/export/measurements.csv')
def export_measurement_csv(db: DB):
    snapshot=payload(db,compact=True)
    content=csv_measurements(snapshot['measurements'],snapshot['candidates'],snapshot['criteria'])
    prefix='SIMULASI' if snapshot['mode']=='synthetic' else 'PENELITIAN'
    return Response(content=content,media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':f'attachment; filename="jpo_{prefix.lower()}_measurements.csv"',
        'Cache-Control':'no-store'})
@router.get('/api/export')
# JSON merupakan snapshot aplikasi (hasil terbaru dan audit terbatas), bukan backup database lengkap atau mekanisme restore.
def export(db: DB):
    data=payload(db);data['exported_at']=now()
    return JSONResponse(data,headers={'Content-Disposition':'attachment; filename="jpo-research-workspace.json"'})
@router.get('/')
def index():
    return FileResponse(ROOT/'web/index.html',headers={'Cache-Control':'no-store'})
