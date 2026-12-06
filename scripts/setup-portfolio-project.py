#!/usr/bin/env python3
"""Bootstrap one private portfolio Project from the reviewed seed.
Requires Python 3.9+ and authenticated GitHub CLI with project scope.
Default is read-only validation; --apply writes Project metadata, never issue bodies.
Existing nonempty classification values are preserved. No publishing or secrets.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / "framework" / "project-seed.json"
C = json.loads(SEED.read_text(encoding="utf-8"))
OWNER, REPO = C["repository"].split("/")
KEYS = {
    "Discipline": "discipline", "Business Outcome": "businessOutcome",
    "Leadership Capability": "leadershipCapability", "Source Project": "sourceProject",
    "Knowledge Maturity": "knowledgeMaturity", "Evidence Maturity": "evidenceMaturity",
    "Priority": "priority",
}
def gh(*args, payload=None, parse=True):
    p = subprocess.run(["gh", *map(str, args)], input=None if payload is None else json.dumps(payload),
                       text=True, encoding="utf-8", capture_output=True)
    if p.returncode:
        raise RuntimeError("gh " + " ".join(map(str, args[:4])) + ": " + p.stderr.strip())
    return json.loads(p.stdout) if parse else p.stdout

def gql(query, **variables):
    r = gh("api", "graphql", "--input", "-", payload={"query": query, "variables": variables})
    if r.get("errors"):
        raise RuntimeError(json.dumps(r["errors"]))
    return r["data"]

def q(v):
    return json.dumps(v, ensure_ascii=True)

def chunks(values, size=15):
    for start in range(0, len(values), size):
        yield values[start:start+size]

def validate():
    rows = C["issues"]
    if len({x["issue"] for x in rows}) != len(rows) or len({x["topicId"] for x in rows}) != len(rows):
        raise ValueError("Duplicate issue or topic ID in seed")
    for row in rows:
        for field, key in KEYS.items():
            if row[key] not in C["fields"][field]:
                raise ValueError(f"Invalid {field} on #{row['issue']}")
    print(f"Validated {len(rows)} seed records, {len(C['fields'])+len(C['dateFields'])+len(C['textFields'])} custom fields, {len(C['views'])} views.")

def project_fields(pid):
    d = gql("""query($id:ID!){node(id:$id){... on ProjectV2{fields(first:100){
      nodes{... on ProjectV2Field{id name dataType}
      ... on ProjectV2SingleSelectField{id name dataType options{id name color description}}
      ... on ProjectV2IterationField{id name dataType}}}}}}""", id=pid)
    return {f["name"]: f for f in d["node"]["fields"]["nodes"] if f and "name" in f}

def project_items(pid):
    result, cursor = {}, None
    while True:
        d = gql("""query($id:ID!,$cursor:String){node(id:$id){... on ProjectV2{
          items(first:50,after:$cursor){pageInfo{hasNextPage endCursor}
          nodes{id isArchived content{... on Issue{number repository{nameWithOwner}}}
          fieldValues(first:50){nodes{... on ProjectV2ItemFieldSingleSelectValue{name field{... on ProjectV2SingleSelectField{name}}}}}}}}}}""",
                id=pid, cursor=cursor)["node"]["items"]
        for item in d["nodes"]:
            content = item.get("content") or {}
            if content.get("repository", {}).get("nameWithOwner", "").lower() != C["repository"].lower():
                continue
            item["selects"] = {v["field"]["name"]: v["name"] for v in item["fieldValues"]["nodes"]
                               if v and v.get("field") and v.get("name")}
            result[content["number"]] = item
        if not d["pageInfo"]["hasNextPage"]:
            return result
        cursor = d["pageInfo"]["endCursor"]

def ensure_options(field, desired):
    existing = field["options"]
    names = {o["name"] for o in existing}
    if set(desired) <= names:
        return
    # Include IDs for all old options so existing values are not cleared.
    opts = [{k:o[k] for k in ("id","name","color","description")} for o in existing]
    opts += [{"name":n,"color":"GRAY","description":""} for n in desired if n not in names]
    gql("""mutation($id:ID!,$opts:[ProjectV2SingleSelectFieldOptionInput!]!){
       updateProjectV2Field(input:{fieldId:$id,singleSelectOptions:$opts}){projectV2Field{... on ProjectV2SingleSelectField{id}}}}""",
        id=field["id"], opts=opts)

def setup_views(pid, fields):
    # API supports named layouts, visible fields and filters. Grouping and roadmap date mapping
    # require UI confirmation; don't overwrite any existing custom views.
    existing = gql("""query($id:ID!){node(id:$id){... on ProjectV2{views(first:100){nodes{id name}}}}}""",id=pid)
    views = {v["name"]:v["id"] for v in existing["node"]["views"]["nodes"]}
    for spec in C["views"]:
        name = spec["name"]
        if name in views:
            print(f"Existing view preserved: {name}")
            continue
        ids = [fields[n]["id"] for n in dict.fromkeys(
            ["Title",spec["groupBy"],"Status","Item Type","Knowledge Maturity","Evidence Maturity","Public Release","Priority","Target Date"])
               if n in fields]
        v = gql("""mutation($id:ID!,$name:String!,$layout:ProjectV2ViewLayout!,$cfg:ProjectV2ViewConfigurationInput){
          createProjectV2View(input:{projectId:$id,name:$name,layout:$layout,configuration:$cfg}){projectV2View{id}}}""",
          id=pid,name=name,layout=spec["layout"],cfg={"visibleFieldIds":ids})
        vid = v["createProjectV2View"]["projectV2View"]["id"]
        if spec["filter"]:
            gql("""mutation($id:ID!,$filter:String!){updateProjectV2View(input:{viewId:$id,filter:$filter}){projectV2View{id}}}""",
                id=vid,filter=spec["filter"])
        print(f"Created view: {name}")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true",help="Create/update the private project and import seed")
    p.add_argument("--project",type=int,help="Use an existing project number (title must match)")
    p.add_argument("--skip-views",action="store_true",help="Skip view API if unavailable")
    args=p.parse_args()
    validate()
    if not args.apply:
        print("Dry run only. No GitHub requests made. Run with --apply after reviewing seed.")
        return
    gh("auth","status",parse=False)
    live=gh("issue","list","--repo",C["repository"],"--state","all","--limit","1000","--json","number,title,url,id,state")
    live={i["number"]:i for i in live}
    for row in C["issues"]:
        i=live.get(row["issue"])
        if not i or not i["title"].startswith("["+row["topicId"]+"]"):
            raise RuntimeError(f"Seed issue #{row['issue']} missing or topic ID changed; review before importing")
    # gh project list includes open projects by default. If using an existing closed
    # project, explicitly select its number and reopen in GitHub before running.
    if args.project:
        project=gh("project","view",args.project,"--owner",OWNER,"--format","json")
        if project["title"] != C["projectTitle"] or project.get("closed"):
            raise RuntimeError("Selected project title does not match or project is closed")
    else:
        projects=gh("project","list","--owner",OWNER,"--limit","100","--format","json")["projects"]
        matches=[x for x in projects if x["title"]==C["projectTitle"]]
        if len(matches)>1:
            raise RuntimeError("Multiple matching projects; select one with --project")
        project=matches[0] if matches else gh("project","create","--owner",OWNER,"--title",C["projectTitle"],"--format","json")
    number,pid=project["number"],project["id"]
    print(f"Project #{number}: https://github.com/users/{OWNER}/projects/{number}")
    gh("project","edit",number,"--owner",OWNER,"--visibility","PRIVATE","--description",C["description"],parse=False)
    gh("project","link",number,"--owner",OWNER,"--repo",C["repository"],parse=False)
    fields=project_fields(pid)
    for name,options in C["fields"].items():
        if name not in fields:
            gh("project","field-create",number,"--owner",OWNER,"--name",name,"--data-type","SINGLE_SELECT","--single-select-options",",".join(options),parse=False)
        elif fields[name]["dataType"]!="SINGLE_SELECT":
            raise RuntimeError(f"Incompatible field: {name}")
        else:
            ensure_options(fields[name],options)
    for name,kind in [(n,"TEXT") for n in C["textFields"]]+[(n,"DATE") for n in C["dateFields"]]:
        if name not in fields:
            gh("project","field-create",number,"--owner",OWNER,"--name",name,"--data-type",kind,parse=False)
        elif fields[name]["dataType"]!=kind:
            raise RuntimeError(f"Incompatible field: {name}")
    fields=project_fields(pid)
    ensure_options(fields["Status"],C["status"])
    fields=project_fields(pid)
    initial=project_items(pid)
    missing=[r for r in C["issues"] if r["issue"] not in initial]
    for batch in chunks(missing):
        calls=[f'a{j}:addProjectV2ItemById(input:{{projectId:{q(pid)},contentId:{q(live[r["issue"]]["id"])}}}){{item{{id}}}}'
               for j,r in enumerate(batch)]
        gql("mutation{"+ " ".join(calls)+"}")
        print(f"Imported batch of {len(batch)}")
    items=project_items(pid)
    operations=[]
    new_numbers={r["issue"] for r in missing}
    for row in C["issues"]:
        item=items[row["issue"]]
        if item.get("isArchived"):
            print(f"Archived issue #{row['issue']} preserved; unarchive manually if needed")
            continue
        desired={**C["defaults"], **{f:row[k] for f,k in KEYS.items()}}
        desired["Status"]="Complete" if live[row["issue"]]["state"].upper()=="CLOSED" else "Backlog"
        for name,value in desired.items():
            old=item["selects"].get(name)
            # For newly imported items only, normalize built-in default statuses.
            if old and not (name=="Status" and row["issue"] in new_numbers and old in ("Todo","To do","Done")):
                continue
            field=fields[name]
            opt=next(o["id"] for o in field["options"] if o["name"]==value)
            operations.append((item["id"],field["id"],opt))
    for batch in chunks(operations):
        calls=[f'a{j}:updateProjectV2ItemFieldValue(input:{{projectId:{q(pid)},itemId:{q(i)},fieldId:{q(f)},value:{{singleSelectOptionId:{q(o)}}}}}){{projectV2Item{{id}}}}'
               for j,(i,f,o) in enumerate(batch)]
        gql("mutation{"+ " ".join(calls)+"}")
        print(f"Applied {len(batch)} field values")
    final=project_items(pid)
    unresolved=[]
    for r in C["issues"]:
        item=final.get(r["issue"])
        needed=set(C["defaults"])|set(KEYS)|{"Status"}
        if not item or item.get("isArchived") or not needed<=set(item["selects"]):
            unresolved.append(r["issue"])
    print(f"Seed membership: {sum(r['issue'] in final for r in C['issues'])}/{len(C['issues'])}; incomplete or archived: {unresolved}")
    if not args.skip_views:
        try:
            setup_views(pid,fields)
        except RuntimeError as e:
            print("View API setup incomplete; finish using framework/SETUP.md:",e,file=sys.stderr)
    extra=sorted(set(live)-{r["issue"] for r in C["issues"]})
    if extra:
        print("New issues outside reviewed seed; classify separately:",extra)
    print("Manual completion: check view grouping/filter, roadmap date, auto-add workflow, archive workflow, and status options; see framework/SETUP.md.")
    if unresolved:
        sys.exit(2)

if __name__=="__main__":
    try:
        main()
    except (RuntimeError,ValueError,KeyError,StopIteration) as exc:
        print(f"Setup stopped: {exc}",file=sys.stderr)
        sys.exit(1)
