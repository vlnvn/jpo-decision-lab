import math
from typing import Literal
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, create_model, field_validator, model_validator
from server.map.geometry import district_covers
FIELD_LABELS={'value':'Nilai','source':'Sumber data','period':'Periode','label':'Nama titik','name':'Nama penilai',
    'seed':'Seed','pedestrians_hour':'Penyeberang/jam','peak_15min':'Puncak/15 menit','vehicles_hour':'Kendaraan/jam',
    'speed_kmh':'Kecepatan','latitude':'Lintang','longitude':'Bujur','coordinate_source':'Sumber koordinat',
    'note':'Catatan','intensity':'Intensitas','candidate_id':'Kandidat','code':'Kode kriteria','confirm':'Konfirmasi'}
def _validation_text(err):
    loc=[str(x) for x in err.get('loc',()) if x not in ('body',) and not isinstance(x,int)]
    field=FIELD_LABELS.get(loc[-1],loc[-1]) if loc else None
    kind=err.get('type','');ctx=err.get('ctx') or {}
    if kind=='value_error':text=str(ctx.get('error') or err.get('msg','')).removeprefix('Value error, ')
    elif kind=='greater_than_equal':text=f"minimal {ctx.get('ge')}"
    elif kind=='less_than_equal':text=f"maksimal {ctx.get('le')}"
    elif kind=='string_too_short':text=f"minimal {ctx.get('min_length')} karakter"
    elif kind=='string_too_long':text=f"maksimal {ctx.get('max_length')} karakter"
    elif kind=='missing':text='wajib diisi'
    elif kind in ('float_parsing','int_parsing','float_type','int_type','int_from_float'):text='harus berupa angka yang valid'
    elif kind=='literal_error':text='konfirmasi tidak sesuai'
    else:text=err.get('msg','tidak valid')
    return f'{field}: {text}' if field else text
async def validation_handler(_request:Request,exc:RequestValidationError):
    return JSONResponse(status_code=422,content={'detail':'; '.join(dict.fromkeys(_validation_text(e) for e in exc.errors()))})
def fail(code,message):raise HTTPException(status_code=code,detail=message)
def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):fail(422,'Nilai harus berupa angka yang valid')
    return float(v)
FEASIBILITY_RULES=[
    ('C4.1',lambda v:v<=0,'Tidak ada ruang/lahan efektif untuk struktur JPO (C4.1 = 0 m²)'),
    ('C4.2',lambda v:v>=5,'Hambatan fisik/geometrik pada skor maksimum (C4.2 = 5)'),
]
class CandidateCreate(BaseModel):
    label:str=Field(min_length=3,max_length=110)
class CandidateUpdate(CandidateCreate):
    latitude:float|None=None
    longitude:float|None=None
    coordinate_source:str|None=Field(default=None,max_length=500)
    identity_verified:bool=False
    coordinate_verified:bool=False
    note:str=Field(default='',max_length=700)
    @model_validator(mode='after')
    def validate_map(self):
        if (self.latitude is None)!=(self.longitude is None):raise ValueError('Lintang dan bujur harus diisi bersamaan')
        if self.latitude is not None and not (-90<=self.latitude<=90 and -180<=self.longitude<=180):raise ValueError('Koordinat di luar rentang')
        if self.coordinate_verified and (self.latitude is None or not (self.coordinate_source or '').strip()):raise ValueError('Verifikasi koordinat memerlukan lintang, bujur, dan sumber koordinat')
        if self.coordinate_verified and not district_covers(self.latitude,self.longitude):raise ValueError('Titik terverifikasi harus berada di dalam batas visual Jatinangor')
        if not self.label.strip() or len(self.label.strip())<3:raise ValueError('Nama titik minimal 3 karakter')
        return self
class CriterionDefinition(BaseModel):
    code:str=Field(pattern=r'^C[1-5]\.[1-9][0-9]?$')
    group_index:int=Field(ge=0,le=4)
    label:str=Field(min_length=3,max_length=160)
    direction:Literal['Benefit','Cost']
    unit:str=Field(min_length=1,max_length=60)
    definition:str=Field(min_length=8,max_length=1000)
    @model_validator(mode='after')
    def validate_definition(self):
        if int(self.code[1])-1!=self.group_index:raise ValueError('Kode harus sesuai kelompok kriteria')
        for name,minimum in [('label',3),('unit',1),('definition',8)]:
            value=getattr(self,name).strip()
            if len(value)<minimum:raise ValueError(f'{name} belum lengkap')
            setattr(self,name,value)
        return self
CriteriaConfig = create_model('CriteriaConfig', criteria=(list[CriterionDefinition], Field(min_length=5,max_length=45)), confirm=(Literal['REPLACE_CRITERIA'], ...))
CSVImport = create_model('CSVImport', csv_text=(str, Field(min_length=1,max_length=2_000_000)), confirm=(Literal['IMPORT_FIELD_MEASUREMENTS'], ...))
class SourcedInput(BaseModel):
    candidate_id:str
    source:str=Field(min_length=4,max_length=1000)
    period:str=Field(min_length=3,max_length=200)
class MeasurementUpdate(SourcedInput):
    code:str
    value:float=Field(ge=0)
    checked:bool=False
DemoRequest = create_model('DemoRequest', seed=(int, Field(ge=1,le=999999)), confirm=(Literal['REPLACE_WORKSPACE_WITH_SYNTHETIC'], ...))
ExpertRequest = create_model('ExpertRequest', name=(str, Field(min_length=3,max_length=90)))
class PairInput(BaseModel):
    level:str
    i:int=Field(ge=0)
    j:int=Field(ge=1)
    intensity:int|None  # None clears a previously saved comparison
    @field_validator('intensity')
    @classmethod
    def valid_intensity(cls,v):
        if v is not None and (v==0 or abs(v)>9):raise ValueError('Intensitas harus ±1 sampai ±9')
        return v
JudgmentBatch = create_model('JudgmentBatch', expert_id=(int, ...), pairs=(list[PairInput], Field(max_length=200)))
class ObservationInput(SourcedInput):
    pedestrians_hour:float=Field(ge=0,le=1e8)
    peak_15min:float=Field(ge=0,le=1e8)
    vehicles_hour:float=Field(ge=0,le=1e8)
    speed_kmh:float|None=Field(default=None,ge=0,le=250)
    calibrated:bool=False
    @model_validator(mode='after')
    def valid_period(self):
        for field in ('pedestrians_hour','peak_15min','vehicles_hour'):
            if getattr(self,field)!=int(getattr(self,field)):raise ValueError(f'{FIELD_LABELS[field]} harus bilangan bulat')
        # Puncak adalah maksimum empat interval 15 menit dalam satu jam yang sama: ceil(total/4) <= puncak <= total.
        if self.peak_15min>self.pedestrians_hour:raise ValueError('Puncak 15 menit tidak boleh melebihi total penyeberang per jam')
        if self.peak_15min*4<self.pedestrians_hour:raise ValueError('Puncak 15 menit minimal seperempat total penyeberang per jam (jendela yang sama)')
        if self.calibrated and self.speed_kmh is None:raise ValueError('Tanda kalibrasi memerlukan nilai kecepatan')
        if not self.source.strip() or not self.period.strip():raise ValueError('Sumber dan periode pengamatan wajib diisi')
        return self
ResetRequest = create_model('ResetRequest', confirm=(Literal['CLEAR_ALL_RESEARCH_DATA'], ...))
