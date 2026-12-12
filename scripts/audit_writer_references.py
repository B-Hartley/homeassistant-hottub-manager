"""Local, read-only candidate audit for a Home Assistant thermostat cutover.

Reports literal references and possible broad climate service targets. Never
returns source lines, credentials, or a completeness/authorization assertion.
Use the report alongside loaded automation/script definitions and manual
review of mixed workflows, templates, external clients and hardware controls.
"""
import argparse
import json
import os
from pathlib import Path
import re

ENTITY=re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
CLIMATE_ACTION=re.compile(r"(?<![\w.])climate\.(?:set_temperature|set_hvac_mode|turn_on|turn_off|set_preset_mode)(?![\w.])")
BROAD_TARGET=re.compile(r"\b(?:device_id|area_id|floor_id|label_id)\s*[:\"']|\bentity_id\s*[:\"']\s*['\"]?\s*(?:{{|all\b)")
EXTENSIONS={".yaml",".yml",".json",".py",".jinja",".j2"}
SKIP_DIRS={".git","__pycache__","custom_components","deps","tts","media","www","backups","backup","node_modules","venv",".venv"}
MAX_FILES=10000
MAX_BYTES=4*1024*1024
MAX_LINES_PER_KIND=100
MAX_RESULTS=1000


def scan(root,thermostat,related=(),*,max_files=MAX_FILES,max_bytes=MAX_BYTES):
    root=Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a Home Assistant configuration directory")
    targets=list(dict.fromkeys([thermostat,*related]))
    if len(targets)>100 or not all(isinstance(x,str) and ENTITY.fullmatch(x) for x in targets) or not thermostat.startswith("climate."):
        raise ValueError("Specify a climate entity and valid related entity IDs")
    if type(max_files) is not int or not 1<=max_files<=MAX_FILES or type(max_bytes) is not int or not 1<=max_bytes<=MAX_BYTES:
        raise ValueError("Invalid scan bounds")
    exact=re.compile(r"(?<![\w.])(?:"+"|".join(map(re.escape,targets))+r")(?![\w.])")
    report={"complete_inventory":False,"root_scanned":True,"scanned_files":0,
            "skipped_files":0,"read_failures":0,"limit_reached":False,
            "references":[],
            "limitations":["Literal text only: comments and read-only references may match.",
                           "Templates, aliases, groups, service targets, external clients and hidden storage may evade detection.",
                           "Broad-target flags require manual review; they do not prove a write to this thermostat.",
                           "Skipped secrets, non-dashboard .storage files, component code and excluded directories.",
                           "Never disable a shared workflow in its entirety without reviewing unrelated actions."]}
    def error(_err):
        report["read_failures"]+=1
    for directory,dirs,files in os.walk(root,followlinks=False,onerror=error):
        base=Path(directory)
        dirs[:]=sorted(d for d in dirs if d not in SKIP_DIRS and not (d.startswith(".") and d!=".storage")
                       and not (base/d).is_symlink())
        for name in sorted(files):
            path=base/name
            rel=path.relative_to(root)
            storage=rel.parts[0]==".storage"
            if storage and not (len(rel.parts)==2 and (name=="lovelace" or name.startswith("lovelace."))):
                continue
            if not storage and path.suffix.lower() not in EXTENSIONS:
                continue
            if "secret" in name.lower() or name.startswith("."):
                continue
            if report["scanned_files"]+report["skipped_files"]>=max_files:
                report["limit_reached"]=True
                return report
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size>max_bytes:
                    report["skipped_files"]+=1
                    continue
                with path.open("rb") as stream:
                    raw=stream.read(max_bytes+1)
                if len(raw)>max_bytes:
                    report["skipped_files"]+=1
                    continue
                content=raw.decode("utf-8-sig")
            except (OSError,UnicodeError):
                report["skipped_files"]+=1
                report["read_failures"]+=1
                continue
            report["scanned_files"]+=1
            refs={}
            actions=[]
            broad=[]
            for number,line in enumerate(content.splitlines(),1):
                for entity in set(exact.findall(line)):
                    hit=refs.setdefault(entity,{"count":0,"lines":[]})
                    hit["count"]+=1
                    if len(hit["lines"])<MAX_LINES_PER_KIND:
                        hit["lines"].append(number)
                if CLIMATE_ACTION.search(line):
                    actions.append(number)
                if BROAD_TARGET.search(line):
                    broad.append(number)
            if not refs and not (actions and broad):
                continue
            report["references"].append({"file":rel.as_posix(),"entities":refs,
                "climate_action_count":len(actions),"climate_action_lines":actions[:MAX_LINES_PER_KIND],
                "possible_broad_target":bool(actions and broad),"broad_target_lines":broad[:MAX_LINES_PER_KIND] if actions else []})
            if len(report["references"])>=MAX_RESULTS:
                report["limit_reached"]=True
                return report
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("--thermostat",required=True)
    parser.add_argument("--related",action="append",default=[],help="Related helper, script or mode entity; repeat")
    args=parser.parse_args()
    try:
        print(json.dumps(scan(args.root,args.thermostat,args.related),indent=2,sort_keys=True))
    except (OSError,ValueError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
