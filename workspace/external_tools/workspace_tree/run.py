from pathlib import Path
base = Path('../../files').resolve()
for p in sorted(base.rglob('*')):
    rel = p.relative_to(base)
    print(('DIR  ' if p.is_dir() else 'FILE ') + str(rel))
