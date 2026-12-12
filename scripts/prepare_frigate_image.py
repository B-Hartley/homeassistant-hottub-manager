"""Prepare a minimal, version-pinned Frigate Docker overlay locally.

No Docker commands, network calls, credentials, container changes, or live
configuration changes are performed by this utility. The existing deployment
must be independently backed up and reviewed before using the built image.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

if __package__:
    from .prepare_frigate_evidence import (
        HASHES,HELPER,UPSTREAM,prepare,read_config_json,validate_configuration)
else:
    from prepare_frigate_evidence import (
        HASHES,HELPER,UPSTREAM,prepare,read_config_json,validate_configuration)

IMAGE_RE=re.compile(r"ghcr\.io/blakeblackshear/frigate@sha256:[0-9a-f]{64}")
SOURCE_ROOT="/opt/frigate"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verifier_source(original,patched):
    # This runs in the disposable image during build, not in the camera server.
    return f'''"""Check immutable source bytes and compile the local evidence overlay."""
import hashlib
import pathlib
import runpy
import sys

ROOT=pathlib.Path({SOURCE_ROOT!r})
ORIGINAL={original!r}
PATCHED={patched!r}
HELPER={HELPER!r}

def check(mode):
    hashes=ORIGINAL if mode=="base" else PATCHED
    for name,expected in hashes.items():
        path=ROOT/name
        if not path.is_file() or path.is_symlink():
            raise SystemExit("Missing or non-regular source: "+name)
        data=path.read_bytes()
        if mode=="base":
            actual=hashlib.sha1(f"blob {{len(data)}}\\\\0".replace("\\\\0","\\0").encode()+data).hexdigest()
        else:
            actual=hashlib.sha256(data).hexdigest()
        if actual!=expected:
            raise SystemExit("Unexpected source bytes: "+name)
        if mode=="overlay":
            compile(data,name,"exec")
    if mode=="base":
        if (ROOT/HELPER).exists() or (ROOT/HELPER).is_symlink():
            raise SystemExit("Base already has an evidence helper")
    else:
        mod=runpy.run_path(str(ROOT/HELPER))
        sample=mod["ClassificationEvidence"]().observe(
            mod["TARGET_CAMERA"],100,"Closed",.95,.8,101)
        assert sample=={{"v":1,"kind":"classification","at":100,"value":"unknown"}}
        sample=mod["OccupancyEvidence"]().observe(
            100,[],mod["TARGET_ZONE"],True,101)
        assert sample=={{"v":1,"kind":"occupancy","at":100,"value":"off"}}
    print("Frigate evidence "+mode+" check passed")

if len(sys.argv)!=2 or sys.argv[1] not in ("base","overlay"):
    raise SystemExit("Expected base or overlay")
check(sys.argv[1])
'''


def dockerfile(base,paths):
    lines=[
        "FROM "+base+" AS checked",
        "COPY verify_sources.py /tmp/htm_verify_sources.py",
        "RUN python3 /tmp/htm_verify_sources.py base",
    ]
    for path in paths:
        lines.append("COPY overlay/"+path+" "+SOURCE_ROOT+"/"+path)
    lines.extend([
        "RUN python3 /tmp/htm_verify_sources.py overlay",
        "",
        "FROM "+base,
        'LABEL org.opencontainers.image.description="Frigate with local hot tub frame evidence overlay"',
        'LABEL org.opencontainers.image.revision="'+UPSTREAM+'"',
    ])
    for path in paths:
        target=SOURCE_ROOT+"/"+path
        lines.append("COPY --from=checked "+target+" "+target)
    return "\n".join(lines)+"\n"


def create_context(checkout,config_json,output,base,camera,model,zone):
    if not isinstance(base,str) or not IMAGE_RE.fullmatch(base):
        raise ValueError("Provide the installed official Frigate repository digest, not a mutable tag")
    checkout=Path(checkout).resolve(strict=True)
    config_json=Path(config_json).resolve(strict=True)
    output=Path(output)
    # A separate, new directory prevents accidental inclusion of private
    # configuration or modification of the source checkout.
    parent=output.parent.resolve(strict=True)
    output=parent/output.name
    if output==checkout or checkout in output.parents:
        raise ValueError("Build context must be outside the source checkout")
    if output.exists() or output.is_symlink():
        raise ValueError("Build context must not exist")
    report=validate_configuration(read_config_json(config_json),camera,model,zone)
    changes=prepare(checkout,camera,model,zone)
    paths=sorted(changes)
    expected=set(HASHES)-{"frigate/camera/state.py"}|{HELPER}
    if set(paths)!=expected:
        raise ValueError("Unexpected overlay file inventory")
    patched={name:sha256(changes[name].encode("utf-8")) for name in paths}
    metadata={"schema":1,"base_image":base,"upstream_revision":UPSTREAM,
              "configuration_check":report,"source_blob_hashes":HASHES,
              "overlay_sha256":patched,"physical_acceptance":False}
    output.mkdir(mode=0o700)
    try:
        for path,content in changes.items():
            dest=output/"overlay"/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(content.encode("utf-8"))
        (output/"verify_sources.py").write_text(verifier_source(HASHES,patched),encoding="utf-8")
        (output/"Dockerfile").write_text(dockerfile(base,paths),encoding="utf-8")
        (output/"manifest.json").write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        (output/".dockerignore").write_text("**\n!Dockerfile\n!verify_sources.py\n!overlay/\n!overlay/**\n",encoding="utf-8")
    except BaseException:
        shutil.rmtree(output,ignore_errors=True)
        raise
    return metadata


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout",type=Path)
    parser.add_argument("--config-json",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--base-image",required=True)
    parser.add_argument("--camera",required=True)
    parser.add_argument("--model",required=True)
    parser.add_argument("--zone",required=True)
    args=parser.parse_args()
    try:
        metadata=create_context(args.checkout,args.config_json,args.output,args.base_image,
                                args.camera,args.model,args.zone)
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(metadata,indent=2,sort_keys=True))
    print("Local build context prepared. No image built, container started or deployment changed.")


if __name__=="__main__":
    main()
