"""
Rebuild the edges CSV that run_em_local.py needs from a stored network JSON, so the original EM and
the vectorized EM can both be timed on EXACTLY the same network as a case study.

    python net_to_edges.py brca_case_study.json edges_brca.csv
"""
import json
import sys

import pandas as pd

net = json.load(open(sys.argv[1]))
rows = [{
    "Source_Node": e["source_node"], "Source_Node_Id": e["source_node_id"],
    "Target_Node_Id": e["target_node_id"], "Target_Node": e["target_node"],
    "Interaction_Type": e["interaction_type"], "Info_Source": str(e.get("info_source", "")),
    "Description": e.get("description", ""), "Id": e["id"],
} for e in net["edges"]]
df = pd.DataFrame(rows)
df.to_csv(sys.argv[2], index=False)
print(f"{len(df)} edges, {df['Target_Node'].nunique()} targets, {len(net['nodes'])} nodes in the network -> {sys.argv[2]}")