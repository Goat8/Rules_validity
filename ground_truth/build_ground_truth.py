"""
Pack the AutoNetCan case studies (Supplementary_Data_S1 = breast, S2 = prostate) for compare.html.

For each case study it writes, under ground_truth/<id>/:
    TISON_Rules.txt.gz   the published rules, byte-for-byte (gzip; the raw files are 61-149 MB)
    Cytoscape.csv.gz     the published network edges
and ground_truth/case_studies.json with the configuration and summary numbers shown in the side pane.

    python ground_truth/build_ground_truth.py        (run from the repo root)
"""
import collections
import csv
import glob
import gzip
import json
import os
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "ground_truth")

CASES = [
    {"id": "brca", "dir": "Supplementary_Data_S1", "title": "Breast cancer", "short": "BRCA",
     "supplement": "AutoNetCan Supplementary Data S1"},
    {"id": "prostate", "dir": "Supplementary_Data_S2", "title": "Prostate cancer", "short": "PRAD",
     "supplement": "AutoNetCan Supplementary Data S2"},
]
TOKEN = re.compile(r"[A-Za-z0-9_.\-:]+")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def first_col(path):
    with open(path, newline="") as f:
        r = csv.reader(f)
        next(r, None)
        return {x[0] for x in r if x}


def xlsx_rows(path):
    """Plain cell values of the first sheet (no openpyxl needed)."""
    z = zipfile.ZipFile(path)
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            ss.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    out = []
    for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter("{%s}row" % NS["m"]):
        vals = []
        for c in row.findall("m:c", NS):
            v = c.find("m:v", NS)
            x = v.text if v is not None else ""
            if c.get("t") == "s" and x:
                x = ss[int(x)]
            elif c.get("t") == "inlineStr":
                x = "".join(t.text or "" for t in c.iter("{%s}t" % NS["m"]))
            vals.append((x or "").strip())
        out.append(vals)
    return out


def literature(d):
    nodes = edges = None
    f = glob.glob(os.path.join(d, "04_Case_Study_Comparison", "01_*.xlsx"))
    if f:
        last = [r[-1] for r in xlsx_rows(f[0])[1:] if r and r[0]]
        nodes = {"total": len(last), "present": sum(x == "Present" for x in last),
                 "absent": sum(x == "Absent" for x in last)}
    f = glob.glob(os.path.join(d, "04_Case_Study_Comparison", "02_*.xlsx"))
    if f:
        last = [r[-1] for r in xlsx_rows(f[0]) if r and r[-1].endswith(("Interaction", "Found"))]
        c = collections.Counter(last)
        edges = {"total": len(last), "direct": c["Direct Interaction"],
                 "indirect": c["Indirect Interaction"], "not_found": c["No Interaction Found"]}
    return {"nodes": nodes, "edges": edges}


def rule_stats(path):
    real = undef = toomany = const = self_only = 0
    nregs, nterms = [], []
    for line in open(path):
        if "=" not in line:
            continue
        t, r = line.split("=", 1)
        t, r = t.strip(), r.strip()
        low = r.lower()
        if low == "undefined" or not r:
            undef += 1
            continue
        if low.startswith("too many"):
            toomany += 1
            continue
        regs = {x for x in TOKEN.findall(r) if x not in ("0", "1")}
        if not regs:
            const += 1
            continue
        real += 1
        nregs.append(len(regs))
        nterms.append(r.count("||") + 1)
        if regs == {t}:
            self_only += 1
    return {"targets": real + undef + toomany + const, "real": real, "undefined": undef,
            "too_many": toomany, "constant": const, "self_only": self_only,
            "regulators_median": statistics.median(nregs), "regulators_max": max(nregs),
            "terms_median": statistics.median(nterms), "terms_max": max(nterms),
            "bracketed_share": None}


def build(case):
    d = os.path.join(ROOT, case["dir"])
    acq = os.path.join(d, "01_Node_Acquisition")
    deg = rows(os.path.join(acq, "01_DEGs", "detailed_results.csv"))
    mut = rows(os.path.join(acq, "02_Frequently_Mutated", "detailed_results.csv"))
    sig = rows(os.path.join(acq, "03_Cancer_Signature", "summary_results.csv"))
    sig_detail = rows(os.path.join(acq, "03_Cancer_Signature", "detailed_results.csv"))
    roles = collections.Counter(r["Source"].split("_CancerMine")[0].replace("_", " ") for r in sig)

    enrich = []
    for p in sorted(glob.glob(os.path.join(d, "02_Node_Enrichment", "*"))):
        name = os.path.basename(p)
        m = re.match(r"\d+_Enrichment_(DEGs|Mutational_Frequency|Cancer_Signature_Genes)_(.+)$", name)
        if not m:
            continue
        n_path = max(0, sum(1 for _ in open(os.path.join(p, "pathway_information.csv"))) - 1)
        n_genes = len(first_col(os.path.join(p, "summary_results.csv")))
        enrich.append({"from": m.group(1).replace("_", " ").replace("Mutational Frequency", "Frequently mutated"),
                       "library": m.group(2), "pathways": n_path, "genes": n_genes})

    mapping = rows(glob.glob(os.path.join(d, "03_Node_Mapping_and_Connectivity", "01_*", "mapping_statistics.csv"))[0])[0]
    conn = rows(glob.glob(os.path.join(d, "03_Node_Mapping_and_Connectivity", "02_*", "connectivity_statistics.csv"))[0])[0]
    glob_m = rows(os.path.join(d, "06_Network_Metrics", "Global_Metrics.csv"))[0]
    nodes_m = rows(os.path.join(d, "06_Network_Metrics", "Node_Metrics.csv"))
    hubs = sorted(nodes_m, key=lambda r: -float(r["degree"]))[:10]

    lr = os.path.join(d, "05_Logical_Rules")
    cyto = rows(os.path.join(lr, "Cytoscape.csv"))
    etypes = collections.Counter(r["Interaction Type"] for r in cyto)
    cnodes = {r["Source Node"] for r in cyto} | {r["Target Node"] for r in cyto}
    rs = rule_stats(os.path.join(lr, "TISON_Rules.txt"))
    real_lines = [l for l in open(os.path.join(lr, "TISON_Rules.txt")) if "=" in l]
    bracketed = sum(1 for l in real_lines if "(" in l.split("=", 1)[1])
    rs["bracketed_share"] = round(bracketed / max(1, rs["real"]), 3)

    os.makedirs(os.path.join(OUT, case["id"]), exist_ok=True)
    files = {}
    for src, name in ((os.path.join(lr, "TISON_Rules.txt"), "TISON_Rules.txt.gz"),
                      (os.path.join(lr, "Cytoscape.csv"), "Cytoscape.csv.gz")):
        dst = os.path.join(OUT, case["id"], name)
        raw = open(src, "rb").read()
        with gzip.GzipFile(dst, "wb", compresslevel=9, mtime=0) as g:
            g.write(raw)
        files["rules" if name.startswith("TISON") else "edges"] = {
            "path": f"ground_truth/{case['id']}/{name}", "bytes": len(raw), "gz_bytes": os.path.getsize(dst)}

    f = lambda k: float(glob_m[k])
    return {
        "id": case["id"], "title": case["title"], "short": case["short"], "supplement": case["supplement"],
        "tcga_project": (deg[0].get("Project ID") or "").replace("Project_", ""),
        "cancer": sig_detail[0].get("Cancer_Name", "") if sig_detail else "",
        "boolean_method": "Truth table",
        "acquisition": {"degs": len(deg),
                        "degs_up": sum(r["Gene Regulation"] == "Upregulated" for r in deg),
                        "degs_down": sum(r["Gene Regulation"] == "Downregulated" for r in deg),
                        "mutated": len(mut), "signature": len(sig), "signature_roles": dict(roles)},
        "enrichment": enrich,
        "mapping": {"input": int(mapping["Total_Input_Nodes"]), "mapped": int(mapping["Successfully_Mapped_Nodes"]),
                    "unmapped": int(mapping["Unmapped_Nodes"]), "pairs_found": int(conn["Total_Pairs_Found"])},
        "network": {"nodes": int(f("num_nodes")), "edges": int(f("num_edges")), "density": f("density"),
                    "components": int(f("num_weakly_connected_components")),
                    "largest_component_fraction": f("largest_component_fraction"),
                    "avg_degree": f("avg_degree"), "diameter": int(f("diameter")),
                    "avg_path_length": f("avg_path_length"), "avg_clustering": f("avg_clustering"),
                    "degree_assortativity": f("degree_assortativity")},
        "cytoscape": {"edges": len(cyto), "nodes": len(cnodes), "types": dict(etypes.most_common())},
        "hubs": [{"gene": h["node"], "degree": int(h["degree"]), "in": int(h["in_degree"]),
                  "out": int(h["out_degree"])} for h in hubs],
        "rules": rs,
        "literature": literature(d),
        "files": files,
    }


if __name__ == "__main__":
    out = {"version": 1, "case_studies": [build(c) for c in CASES]}
    with open(os.path.join(OUT, "case_studies.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    for c in out["case_studies"]:
        print(c["id"], c["network"]["nodes"], "nodes", c["network"]["edges"], "edges", c["rules"]["real"], "rules",
              {k: v["gz_bytes"] for k, v in c["files"].items()})
