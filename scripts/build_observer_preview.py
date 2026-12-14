"""Create a deterministic, explicitly non-commissioned installation package."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json

ROOT=Path(__file__).resolve().parents[1]

def build(root=ROOT):
    component=root/"custom_components"/"hottub_manager"
    manifest=json.loads((component/"manifest.json").read_text())
    assert manifest["domain"]=="hottub_manager"
    version=manifest["version"]
    assert f'VERSION = "{version}"' in (component/"version.py").read_text(), "Python version mismatch"
    assert f'const HOTTUB_MANAGER_CARD_VERSION = "{version}";' in (root/"www"/"hottub-manager-card.js").read_text(), "Card version mismatch"
    bundled=component/"www"/"hottub-manager-card.js"
    assert bundled.read_bytes()==(root/"www"/"hottub-manager-card.js").read_bytes(), "Bundled card differs from legacy copy"
    paths=[p for p in component.rglob("*") if p.is_file() and (p.suffix in (".py",".json",".yaml") or (p.parent==component/"brand" and p.name in ("icon.png","icon@2x.png"))) and "__pycache__" not in p.parts]
    paths.append(bundled)
    paths.append(root/"www"/"hottub-manager-card.js")
    paths.extend(root/"docs"/name for name in (
        "observer-install.md", "actions.md", "supervised-command.md", "quality-review.md"
    ))
    out=root/"dist"/"hottub-manager-observer-preview.zip"
    out.parent.mkdir(exist_ok=True)
    with ZipFile(out,"w",compression=ZIP_DEFLATED) as z:
        for p in sorted(paths):
            name=p.relative_to(root).as_posix()
            info=ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.compress_type=ZIP_DEFLATED
            z.writestr(info,p.read_bytes())
    return out

if __name__=="__main__":
    print(build())
