"""Package only the portable, credential-free Agent Skill (no runtime files)."""
from pathlib import Path
import shutil
import zipfile
ROOT=Path(__file__).resolve().parents[1]
source=ROOT/'skills/taskline'
with zipfile.ZipFile(ROOT/'taskline-skill.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(source.rglob('*')):
        if path.is_file():
            assert path.suffix in ('.md','.json','.yaml'),path
            archive.write(path,Path('taskline')/path.relative_to(source))
shutil.copyfile(ROOT/'taskline-skill.zip',ROOT/'static/taskline-skill.zip')
print('Packaged taskline-skill.zip and static download')
