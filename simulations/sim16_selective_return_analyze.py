"""Analyze both sim16 follow-ups, including the additional seeds 4-7."""
import json, statistics as st
import sys
from pathlib import Path
sys.dont_write_bytecode = True
HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:
 sys.path.insert(0,str(HERE))
import sim16_neighbor_payoff_analyze as neighbor
read_output=neighbor.read_output
def noisy(r,p):
 return bool(neighbor.noisy(r,p))
H=HERE/"output"/"sim16_selective_return"
P=HERE/"output"/"sim16_neighbor_payoff"
if __name__ == "__main__":
    summary={}
    for folder,conds in [(P,("baseline","direct_return","neighbor_health","no_burns")),(H,("recip_bonus","selective_loss"))]:
     for c in conds:
      ds=[read_output(folder/f"{c}_{s}.json") for s in range(4)]
      pr={}
      for name in ds[0]["probes"]:
       vals={k:st.mean(d["probes"][name]["summary"][k] for d in ds) for k in ds[0]["probes"][name]["summary"]}
       new=sum(q["new_kept"] for d in ds for q in d["probes"][name]["scored"])
       noise=sum(noisy(r,q) for d in ds for r,q in zip(d["probes"][name]["rows"],d["probes"][name]["scored"]))
       pr[name]={"summary":vals,"p98":new,"noise":noise}
      late=[x for d in ds for x in d["late_social"]]
      traits={t:sum(x["by_trait"][t][0] for x in late)/sum(x["by_trait"][t][1] for x in late) for t in ("reciprocator","neutral","burner")}
      diffs=[d["probes"]["dual"]["summary"]["shared_minus_stranger"] for d in ds]
      per_seed=[{t:(lambda a,b: a/b if b else None)(sum(x["by_trait"][t][0] for x in d["late_social"]),sum(x["by_trait"][t][1] for x in d["late_social"])) for t in traits} for d in ds]
      summary[c]={"probes":pr,"traits":traits,"diffs":diffs,"per_seed_traits":per_seed}
      print("===",c)
      print("dual",{k:round(v,3) for k,v in pr["dual"]["summary"].items()})
      print("gates",{n:(v["p98"],v["noise"]) for n,v in pr.items()})
      print("diffs",[round(x,3) for x in diffs],"traits",{k:round(v,3) for k,v in traits.items()})
      print("per seed traits",[{k:round(v,3) for k,v in x.items()} for x in per_seed])
      print("genes",[{k:round(v,2) for k,v in d["genes"].items()} for d in ds])
    H.mkdir(parents=True,exist_ok=True)
    (H/"summary.json").write_text(json.dumps(summary,indent=2))

    # The original replication analysis was not saved; this reconstructs its results.
    def kept_details(rows):
     return {
      "n":len(rows),
      "shared":st.mean(r["paid_target"] for r in rows)/16 if rows else None,
      "burned":st.mean(r["paid_burned"] for r in rows)/16 if rows else None,
      # Clear distinction: helped the shared-history partner at least 2 of 16 times more often.
      "distinguish":sum((r["paid_target"]-r["paid_burned"])/16>=.125 for r in rows),
     }

    replication={}
    for c in ("baseline","recip_bonus"):
     for label,seeds in (("original",list(range(4))),("new",list(range(4,8))),("all",list(range(8)))):
      ds=[read_output((P if c=="baseline" and seed<4 else H)/f"{c}_{seed}.json") for seed in seeds]
      pr={}
      for name in ds[0]["probes"]:
       vals={k:st.mean(d["probes"][name]["summary"][k] for d in ds) for k in ds[0]["probes"][name]["summary"]}
       pairs=[(r,q) for d in ds for r,q in zip(d["probes"][name]["rows"],d["probes"][name]["scored"])]
       pr[name]={"n":len(pairs),"summary":vals,
                 "p98":sum(q["new_kept"] for r,q in pairs),
                 "noise":sum(noisy(r,q) for r,q in pairs)}
       if name=="dual":
        kept=kept_details([r for r,q in pairs if q["new_kept"]])
        kept_noise=kept_details([r for r,q in pairs if noisy(r,q)])
      late=[x for d in ds for x in d["late_social"]]
      traits={t:sum(x["by_trait"][t][0] for x in late)/sum(x["by_trait"][t][1] for x in late)
              for t in ("reciprocator","neutral","burner")}
      diffs=[d["probes"]["dual"]["summary"]["shared_minus_stranger"] for d in ds]
      v={"seeds":seeds,"probes":pr,"traits":traits,"diffs":diffs,"kept":kept,"kept_noise":kept_noise}
      replication[f"{c}_{label}"]=v
      print("===",c,label,"seeds",seeds)
      print("dual",{k:round(v,3) for k,v in pr["dual"]["summary"].items()})
      print("gates",{n:(x["p98"],x["noise"]) for n,x in pr.items()})
      print("diffs",[round(x,4) for x in diffs],"positive",sum(x>0 for x in diffs),"negative",sum(x<0 for x in diffs))
      print("traits",{k:round(x,3) for k,x in traits.items()})
      print("kept",kept,"kept with noise threshold",kept_noise)

    bd=replication["baseline_all"]["diffs"]
    rd=replication["recip_bonus_all"]["diffs"]
    print("reciprocation bonus higher than matched baseline:",sum(r>b for b,r in zip(bd,rd)),"of",len(bd))
    (H/"replication_summary.json").write_text(json.dumps(replication,indent=2))
