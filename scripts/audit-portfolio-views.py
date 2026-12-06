#!/usr/bin/env python3
"""Audit saved views in the existing private Project; --repair fixes missing
metadata and filters only after checking candidate filter membership via GitHub.
No issue edits, deletions, new Projects, or publication approvals.
"""
import argparse
import json
import runpy
import sys
from pathlib import Path

B = runpy.run_path(str(Path(__file__).with_name("setup-portfolio-project.py")))
C, gh, gql = B["C"], B["gh"], B["gql"]
KEYS, chunks, q = B["KEYS"], B["chunks"], B["q"]
OWNER = C["repository"].split("/")[0]
SEED = {r["issue"]: r for r in C["issues"]}
ACTIVE = {"Ready", "In Progress", "Review"}

def read_items(pid):
    out, cursor = {}, None
    while True:
        d = gql("""query($id:ID!,$cursor:String){node(id:$id){... on ProjectV2{
          items(first:50,after:$cursor){pageInfo{hasNextPage endCursor}
          nodes{id isArchived content{... on Issue{number state repository{nameWithOwner}}}
          date:fieldValueByName(name:"Target Date"){... on ProjectV2ItemFieldDateValue{date}}
          fieldValues(first:50){nodes{... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2SingleSelectField{name}}}}}}}}}}""",
                id=pid,cursor=cursor)["node"]["items"]
        for item in d["nodes"]:
            c = item.get("content") or {}
            if c.get("repository",{}).get("nameWithOwner","").lower()!=C["repository"].lower():
                continue
            item["values"] = {v["field"]["name"]:v["name"] for v in item["fieldValues"]["nodes"]
                              if v and v.get("field") and v.get("name")}
            out[c["number"]] = item
        if not d["pageInfo"]["hasNextPage"]:
            return out
        cursor=d["pageInfo"]["endCursor"]

def views(pid):
    d=gql("""query($id:ID!){node(id:$id){... on ProjectV2{views(first:100){
      nodes{id name number layout filter groupByFields(first:10){nodes{... on ProjectV2SingleSelectField{name} ... on ProjectV2Field{name} ... on ProjectV2IterationField{name}}}
      verticalGroupByFields(first:10){nodes{... on ProjectV2SingleSelectField{name} ... on ProjectV2Field{name} ... on ProjectV2IterationField{name}}}}}}}}""",id=pid)
    return {v["name"]:v for v in d["node"]["views"]["nodes"]}

def rest_ids(number, view=None, filter_text=None):
    path=f"users/{OWNER}/projectsV2/{number}"
    path += f"/views/{view}/items" if view is not None else "/items"
    args=["api","--method","GET",path,"--paginate","--slurp","-H","Accept: application/vnd.github+json",
          "-H","X-GitHub-Api-Version: 2026-03-10","-f","per_page=100"]
    if filter_text is not None:
        args += ["-f","q="+filter_text]
    pages=gh(*args)
    ids=set()
    for page in pages:
        if isinstance(page,dict):
            page=page.get("items")
        if not isinstance(page,list):
            raise RuntimeError("Unexpected REST page structure; cannot verify membership")
        for item in page:
            if "node_id" not in item:
                raise RuntimeError("REST item lacks node_id; cannot verify membership")
            ids.add(item["node_id"])
    return ids

def expected(name, items):
    out=set()
    for n,item in items.items():
        if item.get("isArchived"):
            continue
        v=item["values"]
        kind=v.get("Item Type")
        if name=="Command Center":
            match=True
        elif name=="Active Investigations":
            match=kind=="Investigation" and v.get("Status") in ACTIVE
        elif name=="Publication Pipeline":
            match=kind=="Publication"
        elif name=="Roadmap":
            match=bool((item.get("date") or {}).get("date"))
        else:
            match=kind=="Investigation"
        if match:
            out.add(item["id"])
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project",type=int,default=4)
    p.add_argument("--repair",action="store_true")
    args=p.parse_args()
    project=gh("project","view",args.project,"--owner",OWNER,"--format","json")
    if project["title"]!=C["projectTitle"] or project.get("public") is True:
        raise RuntimeError("Project title or visibility mismatch; refusing to modify")
    pid=project["id"]
    items=read_items(pid)
    missing=set(SEED)-set(items)
    archived=[n for n in SEED if n in items and items[n].get("isArchived")]
    print(f"Seed membership: {len(SEED)-len(missing)}/{len(SEED)}; missing: {sorted(missing)}; archived: {archived}")
    if missing:
        print("For missing issues only, use the original bootstrap with --apply --project",args.project,"--skip-views, then rerun this audit.")
    fields=B["project_fields"](pid)
    updates=[]
    incomplete=[]
    different=[]
    for n,r in SEED.items():
        if n not in items or items[n].get("isArchived"):
            continue
        item=items[n]
        desired={**C["defaults"],**{f:r[k] for f,k in KEYS.items()}}
        desired["Status"]="Complete" if item["content"]["state"]=="CLOSED" else "Backlog"
        for name,value in desired.items():
            old=item["values"].get(name)
            if old:
                if name not in ("Status","Public Release","Featured") and old!=value:
                    different.append((n,name,old,value))
                continue
            incomplete.append((n,name))
            f=fields[name]
            opt=next(o["id"] for o in f["options"] if o["name"]==value)
            updates.append((item["id"],f["id"],opt))
    print("Missing field values:",incomplete)
    print("Existing classifications differing from seed (preserved):",different)
    # No repair before confirming the account can read saved view membership.
    # The REST view endpoint does not accept GitHub App or fine-grained PAT tokens.
    vmap=views(pid)
    if "Command Center" not in vmap:
        raise RuntimeError("Command Center not found")
    rest_ids(args.project,vmap["Command Center"]["number"])
    if args.repair and updates:
        for batch in chunks(updates):
            calls=[f'a{j}:updateProjectV2ItemFieldValue(input:{{projectId:{q(pid)},itemId:{q(i)},fieldId:{q(f)},value:{{singleSelectOptionId:{q(o)}}}}}){{projectV2Item{{id}}}}'
                   for j,(i,f,o) in enumerate(batch)]
            gql("mutation{"+" ".join(calls)+"}")
        items=read_items(pid)
        print(f"Filled {len(updates)} previously empty values; existing values preserved.")
    names={v["id"]:n for n,v in items.items()}
    known=set(names)
    unresolved=bool(missing or archived or (incomplete and not args.repair))
    wrong_kind=[n for n in SEED if n in items and items[n]["values"].get("Item Type")!="Investigation"]
    if wrong_kind:
        print("Seed issues not classified Investigation (review before changing):",wrong_kind)
        unresolved=True

    # Determine a working custom field qualifier using nonempty known investigations.
    # Never trust a syntactically accepted filter without checking returned item IDs.
    inv_expected=expected("Knowledge Library",items)
    qualifier=None
    if inv_expected:
        for candidate in ('item-type','"Item Type"','itemtype','"item type"'):
            try:
                actual=rest_ids(args.project,filter_text=candidate+":Investigation") & known
                if actual==inv_expected:
                    qualifier=candidate
                    break
            except RuntimeError:
                continue
    print("Validated investigation qualifier:",qualifier or "none; use GitHub filter autocomplete")
    for spec in C["views"]:
        name=spec["name"]
        if name not in vmap:
            print(f"{name}: MISSING VIEW")
            unresolved=True
            continue
        v=vmap[name]
        want=expected(name,items)
        got=rest_ids(args.project,v["number"]) & known
        # Roadmap can legitimately include unscheduled items in the backlog panel.
        if name=="Roadmap":
            dated_missing=want-got
            print(f"{name}: {len(want)} dated items, {len(dated_missing)} missing; undated backlog may also be shown. Check timeline date mapping in UI.")
            unresolved |= bool(dated_missing)
            continue
        if args.repair and got!=want:
            proposed=None
            if name=="Command Center":
                proposed=""
            elif qualifier:
                proposed=qualifier+(":Publication" if name=="Publication Pipeline" else ":Investigation")
                if name=="Active Investigations":
                    proposed+=' status:Ready,"In Progress",Review'
            if proposed is not None:
                probe=rest_ids(args.project,filter_text=proposed) if proposed else rest_ids(args.project)
                if probe & known == want:
                    gql("""mutation($id:ID!,$filter:String!){updateProjectV2View(input:{viewId:$id,filter:$filter}){projectV2View{id}}}""",
                        id=v["id"],filter=proposed)
                    got=rest_ids(args.project,v["number"]) & known
                    print(f"{name}: saved validated filter {proposed!r}")
                else:
                    print(f"{name}: candidate did not match expected item IDs; no filter change")
        absent=sorted(names[i] for i in want-got)
        extra=sorted(names[i] for i in got-want)
        match=not absent and not extra
        print(f"{name}: {len(got)}/{len(want)} expected repository items; {'PASS' if match else 'FAIL'}")
        if not match:
            print("  Missing:",absent,"Unexpected:",extra,"Saved filter:",repr(v["filter"]))
            unresolved=True
        groups={f.get("name") for k in ("groupByFields","verticalGroupByFields") for f in v[k]["nodes"] if f}
        if spec["groupBy"] and spec["groupBy"] not in groups:
            print("  UI action: set grouping/board column to",spec["groupBy"],"and save")
            unresolved=True
        if v["layout"]!=spec["layout"]:
            print("  UI action: expected layout",spec["layout"],"actual",v["layout"])
            unresolved=True
    print("Audit complete. No issue bodies, publication approvals or existing classifications were changed.")
    return 2 if unresolved else 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except (RuntimeError,KeyError,ValueError,StopIteration) as e:
        print("Audit stopped:",e,file=sys.stderr)
        sys.exit(1)
