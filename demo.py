from pathlib import Path
import tempfile
import json
import trimesh
from engine import run_job
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'example'
    p.mkdir()
    trimesh.creation.box(extents=[40,20,10]).export(p/'source.stl')
    (p/'request.json').write_text(json.dumps({'format':'stl','unit':'mm','action':'inspect'}))
    run_job(p)
    state=json.loads((p/'status.json').read_text())
    if state['state']!='complete':
        raise RuntimeError(state)
    print(json.loads((p/'report.json').read_text())['orientations'])
