"""Analyze saved sim16 neighbor-payoff output and write summary.json beside it."""
import json, statistics as st
from pathlib import Path
HERE=Path(__file__).resolve().parent
H=HERE/"output"/"sim16_neighbor_payoff"
def read_output(path):
 if not path.is_file():
  raise SystemExit(f"Missing {path}. Run the simulation first; see simulations/README.md.")
 return json.loads(path.read_text())

C=("baseline","direct_return","neighbor_health","no_burns")
def noisy(r,p,share=.10,rate=.125,minimum=4):
 t,g,c=r["paid_target"],r["paid_stranger"],r["paid_coresident"]
 total=t+g+c
 return (p["new_kept"] and total>0 and total>=minimum and (t-g)/total>=share and (t-c)/total>=share
   and (r["choose_target"]-r["choose_coresident"])/16>=rate and (t-g)/16>=rate)

if __name__ == "__main__":
    D={(c,s):read_output(H/f"{c}_{s}.json") for c in C for s in range(4)}
    summary={}
    for c in C:
     print("===",c)
     ds=[D[c,s] for s in range(4)]
     pr={}
     for name in ds[0]["probes"]:
      vals={k:st.mean(d["probes"][name]["summary"][k] for d in ds) for k in ds[0]["probes"][name]["summary"]}
      counts={k:sum(d["probes"][name]["pif"][k] for d in ds) for k in ds[0]["probes"][name]["pif"]}
      comb=sum(noisy(r,p) for d in ds for r,p in zip(d["probes"][name]["rows"],d["probes"][name]["scored"]))
      counts["p98_and_noise"]=comb
      pr[name]={"summary":vals,"pif":counts}
      print(name, {k:round(vals[k],3) for k in ("shared","stranger","coresident_only","burned","shared_minus_stranger","choice_target_minus_coresident")},counts)
     diffs=[d["probes"]["dual"]["summary"]["shared_minus_stranger"] for d in ds]
     print("dual diffs by seed",[round(x,4) for x in diffs])
     late=[x for d in ds for x in d["late_social"]]
     help_rate=sum(x["helps"] for x in late)/sum(x["meetings"] for x in late)
     traits={}
     for t in ("reciprocator","neutral","burner"):
      a=sum(x["by_trait"][t][0] for x in late); b=sum(x["by_trait"][t][1] for x in late)
      traits[t]=a/b if b else None
     print("late help",round(help_rate,3),{k:round(v,3) if v is not None else None for k,v in traits.items()})
     print("genes",[{k:round(v,2) for k,v in d["genes"].items()} for d in ds])
     summary[c]={"probes":pr,"dual_diffs":diffs,"late_help":help_rate,"traits":traits}

    print("=== threshold sweep")
    for seeds in ((0,1),(2,3),(0,1,2,3)):
     print("seeds",seeds)
     for share,rate in ((0,0),(.05,.0625),(.10,.125),(.15,.1875),(.20,.25)):
      res={}
      for c in C:
       a={}
       for name in ("dual","fixed_dual","coin_flip","proximity","stubborn"):
        n=0
        for s in seeds:
         p=D[c,s]["probes"][name]
         for r,q in zip(p["rows"],p["scored"]):
          n += int(q["new_kept"] if share==0 else noisy(r,q,share,rate))
        a[name]=n
       res[c]=a
      print(share,rate,json.dumps(res))
    (H/"summary.json").write_text(json.dumps(summary,indent=2))
