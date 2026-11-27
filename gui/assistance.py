"""Explainable processing recommendations; never starts or retries a job."""
import json
from pathlib import Path
from datetime import datetime, timezone


def recommend(report, settings, history, memory_bytes, compatible_previous=False):
    suggestions = []
    def add(code, title, reason, changes, confirmation=False):
        if any(settings.get(k, {'compatible-texturing':False, 'auto-boundary':False, 'split':0, 'max-concurrency':8}.get(k)) != v for k,v in changes.items()):
            suggestions.append({'code':code, 'title':title, 'reason':reason, 'changes':changes,
                                'review_required':confirmation})
    geo = report.get('georeferencing', {})
    blockers = []
    if not geo.get('ready'):
        blockers.append('Complete e valide o GPS das fotos antes da reconstrução. SRT deve corresponder ao vídeo original.')
    budget = report.get('raster_budget') or {}
    if budget.get('unsafe'):
        add('limit_extent', 'Revisar e limitar a área reconstruída',
            'A extensão da malha produziria um raster incompatível com o orçamento de memória. Revise a margem para incluir a área fotografada.',
            {'auto-boundary':True, 'auto-boundary-distance':settings.get('auto-boundary-distance',100)}, True)
        if settings.get('max-concurrency',8)>4:
            add('reduce_concurrency', 'Reduzir tarefas simultâneas para quatro',
                'Reduz a pressão de memória durante a recuperação; não corrige a extensão excessiva da malha.', {'max-concurrency':4})
    error = str((history or {}).get('error') or '')
    if compatible_previous or ('SIGSEGV' in error and ('emendas' in error or 'textur' in error)):
        add('compatible_texturing', 'Usar texturização compatível',
            'O processamento anterior usou esse modo ou falhou nas emendas. O ajuste local será desativado; podem ficar diferenças visuais nas junções.',
            {'compatible-texturing':True}, True)
    # Deliberately avoid proposing split as a substitute for correcting a bad extent.
    gib = memory_bytes / 2**30 if memory_bytes else 0
    threshold = 1000 if gib>=48 else 400 if gib>=24 else 200
    if not budget.get('unsafe') and memory_bytes and report.get('photos',0)>threshold and not settings.get('split',0):
        add('split', 'Processar em blocos sequenciais',
            f'Heurística para {report["photos"]} fotos e {gib:.0f} GiB de RAM: média de {threshold} fotos por bloco. Revise a sobreposição; a junção também usa memória.',
            {'split':threshold, 'split-overlap':settings.get('split-overlap',50)}, True)
    return {'suggestions':suggestions, 'blockers':blockers,
            'notice':'As recomendações preenchem a configuração. Aplicar não inicia processamento; revise as alterações e confirme o georreferenciamento.'}


def write_record(path, data):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False))
    temporary.replace(path)


def begin_record(root, settings, command, report, run_id):
    folder = Path(root) / 'paralaxe_runs'
    if folder.is_symlink(): raise ValueError('Pasta de histórico inválida.')
    folder.mkdir(exist_ok=True)
    path = folder / (run_id + '.json')
    record = {'schema_version':1, 'run_id':run_id, 'started':datetime.now(timezone.utc).isoformat(),
              'state':'starting', 'settings':settings, 'command':command,
              'georeferencing':report.get('georeferencing'), 'raster_budget':report.get('raster_budget'),
              'assistance':report.get('assistance')}
    write_record(path, record)
    return path


def finish_record(path, state, exit_code, error):
    if path is None: return None
    path = Path(path); record = json.loads(path.read_text()); root = path.parent.parent
    outputs = ['odm_orthophoto/odm_orthophoto.tif', 'odm_georeferencing/odm_georeferenced_model.laz', 'odm_report/report.pdf']
    if record['settings'].get('dsm'): outputs.append('odm_dem/dsm.tif')
    if record['settings'].get('dtm'): outputs.append('odm_dem/dtm.tif')
    if not record['settings'].get('skip-3dmodel',False): outputs.append('odm_texturing/odm_textured_model.obj')
    products = []
    for name in outputs:
        item = root / name
        available = item.resolve().is_relative_to(root.resolve()) and item.is_file() and not item.is_symlink() and item.stat().st_size>0
        products.append({'file':name, 'available':available, 'bytes':item.stat().st_size if available else 0})
    validation = {'products':products, 'all_present':all(p['available'] for p in products),
                  'scope':'Verifica presença e tamanho; não certifica CRS, cobertura, escala ou acurácia. Produtos existentes podem ser de execução anterior.'}
    record.update(finished=datetime.now(timezone.utc).isoformat(),state=state,exit_code=exit_code,error=error,validation=validation)
    write_record(path, record)
    return validation
