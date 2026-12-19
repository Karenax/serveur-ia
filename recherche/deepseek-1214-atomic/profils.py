"""Export measured profiles after qualification; do not install them."""
import json
import shutil
import statistics
from pathlib import Path
from analyse import OUT,aggregate
from campagne import BASE,describe

def selection():
    q=json.loads((OUT/"qualification.json").read_text())
    finalists=q["confirmed"]
    rows=aggregate()
    def metrics(p):
        selected=[r for r in rows if r["profil"]==p and r["suite"]=="confirmation" and r["n"]>=3]
        assert len(selected)==3
        speed=statistics.harmonic_mean(r["generation_med"] for r in selected)
        energy=statistics.mean(r["puissance_GPU_W"]/r["generation_med"] for r in selected)
        spread=max((r["generation_max"]-r["generation_min"])/r["generation_med"] for r in selected)
        return speed,energy,spread
    scores={p:metrics(p) for p in finalists}
    perf=max(scores,key=lambda p:scores[p][0])
    everyday=min((p for p in scores if scores[p][0]>=0.95*scores[perf][0]),
                 key=lambda p:(scores[p][1],scores[p][2]))
    return perf,everyday,scores

def export_config(p):
    cfg=describe(p)
    cfg["log"]=str(BASE/"deepseek-1214-session.log")
    cfg["env"]["DS4_LANE_CAL"]="none"
    return cfg

def save():
    perf,everyday,scores=selection()
    profiles=OUT/"profils"
    profiles.mkdir(exist_ok=True)
    for name,p in (("performance-maximale",perf),("usage-quotidien",everyday)):
        cfg=export_config(p)
        cfg["env"]["DS4_LANE_CAL"]="none"
        (profiles/(name+".json")).write_text(json.dumps(cfg,indent=2),encoding="utf-8")
    dual=json.loads((OUT/"cohabitation.json").read_text()) if (OUT/"cohabitation.json").exists() else {}
    if "simultaneous" in dual:
        cfg=export_config("none")
        cfg.update(host="127.0.0.1",port=18081)
        cfg["args"]+=["--vram-experts","0","--reserve-mib","512"]
        cfg["env"]["DS4_LANE_CAL"]="none"
        multi="Configuration isolée testée pour deux services locaux. Qwen réserve 8192 Mio, DeepSeek utilise un budget experts nul et fonctionne sans drafter. Reproduire les arguments Qwen du fichier cohabitation.json avec cohabitation.py --compact. Le service Qwen habituel conserve son profil."
    else:
        cfg=export_config(everyday)
        cfg["env"]["DS4_LANE_CAL"]="none"
        multi="Accès alterné à la RTX 4080 avec le lanceur. Qwen et DeepSeek disposent chacun du GPU pendant leur tour. EG2 reste chargé sur la P2200."
    (profiles/"multi-agents.json").write_text(json.dumps(cfg,indent=2),encoding="utf-8")
    summary={"performance":perf,"quotidien":everyday,"multi_agents":multi,
             "scores_confirmes":{p:dict(tokens_s=s[0],GPU_J_par_token=s[1],dispersion_relative_max=s[2]) for p,s in scores.items()}}
    (profiles/"selection.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary


if __name__=="__main__":print(json.dumps(save(),ensure_ascii=False))
