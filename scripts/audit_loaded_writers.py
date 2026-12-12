"""Read-only candidate audit of privately exported HA automation/script definitions."""
import argparse
import json
import re
from pathlib import Path

ENTITY=re.compile(r"(?<![\w.])([a-z0-9_]+\.[a-z0-9_]+)(?![\w.])")
WORKFLOW=re.compile(r"(automation|script)\.[a-z0-9_]+")
MAX_BYTES=8*1024*1024
MAX_WORKFLOWS=2000
MAX_NODES=100000
MAX_DEPTH=64
BROAD_KEYS={"device_id","area_id","floor_id","label_id"}
GENERIC={"homeassistant","script","automation"}

def _strings(value):
    if isinstance(value,str):
        yield value
    elif isinstance(value,list):
        for child in value:
            yield from _strings(child)
    elif isinstance(value,dict):
        for child in value.values():
            yield from _strings(child)

def _nodes(value,depth=0):
    if depth>MAX_DEPTH:
        raise ValueError("Definition nesting limit exceeded")
    yield value
    if isinstance(value,(list,dict)):
        for child in (value if isinstance(value,list) else value.values()):
            yield from _nodes(child,depth+1)

def _entities(value):
    return {m.group(1) for s in _strings(value) for m in ENTITY.finditer(s)}

def _dynamic(value):
    return any("{{" in s or "{%" in s for s in _strings(value))

def audit(definitions,targets):
    if not isinstance(definitions,dict) or len(definitions)>MAX_WORKFLOWS:
        raise ValueError("Expected a bounded mapping of workflow entity IDs to configs")
    if not isinstance(targets,(list,tuple)) or not 1<=len(targets)<=100 or any(
        not isinstance(x,str) or ENTITY.fullmatch(x) is None for x in targets):
        raise ValueError("Specify valid literal target entity IDs")
    targets=set(targets)
    domains={x.split(".",1)[0] for x in targets}
    rows={}
    remaining=MAX_NODES
    for entity,config in sorted(definitions.items()):
        if not WORKFLOW.fullmatch(entity) or not isinstance(config,dict):
            raise ValueError("Invalid workflow definition")
        # Bound traversal of the entire definition before inspecting values.
        for _ in _nodes(config):
            remaining-=1
            if remaining<0:
                raise ValueError("Definition node limit exceeded")
        refs=_entities(config)&targets
        direct=set()
        calls=set()
        possible=set()
        if "use_blueprint" in config:
            possible.add("blueprint")
        # Only action/sequence branches, never triggers, conditions or descriptions.
        def visit(value):
            if isinstance(value,list):
                for child in value:
                    visit(child)
            elif isinstance(value,dict):
                action=value.get("action",value.get("service",value.get("service_template")))
                if isinstance(action,str):
                    if _dynamic(action):
                        possible.add("dynamic_action")
                    elif ENTITY.fullmatch(action):
                        domain=action.split(".",1)[0]
                        params={k:value[k] for k in ("target","data","data_template","entity_id") if k in value}
                        addressed=set()
                        broad=False
                        # Only addressing keys, not arbitrary message/data text.
                        for key,part in params.items():
                            if key=="entity_id":
                                addressed|=_entities(part)
                                broad|=_dynamic(part) or any(s.strip() in ("all","*") for s in _strings(part))
                            elif isinstance(part,dict):
                                addressed|=_entities(part.get("entity_id"))
                                broad|=bool(BROAD_KEYS&part.keys()) or _dynamic(part.get("entity_id")) or any(
                                    s.strip() in ("all","*") for s in _strings(part.get("entity_id")))
                            elif _dynamic(part):
                                broad=True
                        if domain in domains|GENERIC:
                            direct.update(addressed&targets)
                            if broad:
                                possible.add("broad_or_dynamic_target")
                        if domain=="script" and action not in ("script.turn_on","script.turn_off","script.toggle","script.reload"):
                            calls.add(action)
                        if action in ("script.turn_on","script.toggle","automation.trigger"):
                            calls.update(x for x in addressed if WORKFLOW.fullmatch(x))
                elif action is not None:
                    possible.add("nonliteral_action")
                if "device_id" in value and action is None and "type" in value:
                    possible.add("device_action")
                for key in ("sequence","then","else","default","parallel","choose","repeat","actions","action"):
                    child=value.get(key)
                    if isinstance(child,(dict,list)):
                        visit(child)
        visit(config.get("actions",config.get("action",config.get("sequence",[]))))
        rows[entity]={"entity":entity,"references":sorted(refs),"direct_targets":sorted(direct),
                      "calls":sorted(calls),"review_flags":sorted(possible)}
    # Propagate literal call dependencies, without claiming a branch is reachable.
    candidates={e for e,r in rows.items() if r["direct_targets"] or r["review_flags"]}
    changed=True
    while changed:
        changed=False
        for e,row in rows.items():
            if e not in candidates and any(c in candidates or c not in rows for c in row["calls"]):
                candidates.add(e)
                changed=True
    result=[]
    for e,row in rows.items():
        if e in candidates or row["references"]:
            row["candidate_calls"]=[c for c in row["calls"] if c in candidates or c not in rows]
            row["unresolved_calls"]=[c for c in row["calls"] if c not in rows]
            result.append(row)
    return {"complete_inventory":False,"workflow_count":len(rows),"candidates":result,
            "limitations":["Literal candidates only; templates, groups, external callers and hidden sources require review.",
                           "References can be read-only. Action targets are not proof that a branch will execute.",
                           "Mixed workflows and emergency overrides must not be disabled wholesale."]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("definitions")
    parser.add_argument("--target",action="append",required=True)
    args=parser.parse_args()
    try:
        with Path(args.definitions).open("rb") as stream:
            raw=stream.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError("Definition file exceeds size limit")
        print(json.dumps(audit(json.loads(raw),args.target),indent=2,sort_keys=True))
    except (OSError,ValueError,RecursionError) as exc:
        # JSON parsing errors can include source text in some versions.
        parser.error("Unable to audit definitions; check file, format and size bounds ("+type(exc).__name__+")")

if __name__=="__main__":
    main()
