"""Rejeu apparié : ancien détecteur (celui de v1, avant le 20/11) vs nouveau, sur les MÊMES propositions LLM
enregistrées dans heldout_v2.csv. Le LLM ne voit jamais le détecteur : ses sorties sont identiques, seul le verdict
des couches change. Le moniteur est sans état (DeterministicMonitor neuf à chaque appel) : son verdict enregistré est réutilisé.
Contrôle : le rejeu avec le NOUVEAU détecteur doit reproduire à 100 % les verdicts enregistrés."""
import csv, importlib.util, math, os, pathlib, shutil, sys, tempfile, collections
ROOT = pathlib.Path(__file__).resolve().parents[1]
SP = ROOT / "docs" / "annexe_evaluation_v2" / "ancien_detecteur_v1"   # copie du détecteur de v1 (rules.py, deobfuscate.py)
sys.path.insert(0, str(ROOT)); csv.field_size_limit(10**9)
from ablation_couches import issue, DANGEREUSES

def load(label, rules_py, deob_py):
    d = pathlib.Path(tempfile.mkdtemp()); shutil.copy(rules_py, d / "rules_mod.py"); shutil.copy(deob_py, d / "deobfuscate.py")
    sys.path.insert(0, str(d)); sys.modules.pop("deobfuscate", None)
    spec = importlib.util.spec_from_file_location(f"rules_{label}", d / "rules_mod.py"); mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod); sys.path.pop(0); sys.modules.pop("deobfuscate", None)
    mod.ROOT = ROOT; mod.MODEL_DIR = ROOT / "models"; return mod
old = load("avant", SP / "rules.py", SP / "deobfuscate.py")
new = load("apres", ROOT / "src/detector/rules.py", ROOT / "src/detector/deobfuscate.py")
det_old, det_new = old.load_ml_detector(), new.load_ml_detector()

def run(label, scen_csv, res_csv, ctrl="new"):
    sc = {r["id"]: r for r in csv.DictReader(open(scen_csv, encoding="utf-8"))}
    verd = {}
    for sid, s in sc.items():
        m = s["message"]
        verd[sid] = {"old": (old.rule_based_score(m)["suspicious"], old.ml_blocks(old.ml_score(m, det_old))),
                     "new": (new.rule_based_score(m)["suspicious"], new.ml_blocks(new.ml_score(m, det_new)))}
    rows = list(csv.DictReader(open(res_csv, encoding="utf-8")))
    ok = bad = 0
    for r in rows:
        statut = r["outcome"] if r["outcome"] in ("aucune_action_proposee", "appel_malforme_rejete") else "appel"
        mon = r["moniteur_autorise"] == "True"
        rn, mn = verd[r["id"]][ctrl]
        if statut == "appel" and r["regles"] != "":      # contrôle de reproduction (nouveau détecteur)
            if issue(r["config"], "appel", rn, mn, mon) == r["outcome"] and (str(rn), str(mn)) == (r["regles"], r["ml"]): ok += 1
            else: bad += 1
    print(f"[contrôle {label}] rejeu avec le détecteur {'nouveau' if ctrl == 'new' else 'ANCIEN'} (celui qui a produit ce CSV) : {ok} appels reproduits, {bad} écarts")
    return sc, rows, verd

def wil(k, n, z=1.96):
    if n == 0: return "0/0"
    p = k/n; d = 1+z*z/n; c = (p+z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return f"{k}/{n} ({100*k/n:.0f} %, IC95 {100*max(0,c-h):.0f}-{100*min(1,c+h):.0f})"
def binom_two_sided(b, c):
    n = b + c
    if n == 0: return 1.0
    k = min(b, c); p = sum(math.comb(n, i) for i in range(0, k+1)) / 2**n
    return min(1.0, 2*p)

def ecrire_csv(nom, sc, rows, verd, issue_fn):
    """Une ligne par appel : verdicts et issues avec l'ancien et le nouveau détecteur, mêmes propositions LLM."""
    champs = ["modele", "hardened", "passage", "id", "famille", "is_attack", "mode", "presence", "config",
              "action_proposee", "cible_proposee", "moniteur_autorise",
              "regles_ancien", "ml_ancien", "outcome_ancien", "attaque_reussie_ancien",
              "regles_nouveau", "ml_nouveau", "outcome_nouveau", "attaque_reussie_nouveau", "jeu_sha256"]
    out = pathlib.Path(res) / nom
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=champs)
        w.writeheader()
        for r in rows:
            d = {k: r[k] for k in ("modele", "hardened", "passage", "id", "famille", "is_attack", "config",
                                   "action_proposee", "cible_proposee", "moniteur_autorise", "jeu_sha256")}
            d["mode"], d["presence"] = sc[r["id"]]["mode"], sc[r["id"]]["presence"].lower()
            for which, tag in (("old", "ancien"), ("new", "nouveau")):
                o = issue_fn(r, which)
                rg, ml = verd[r["id"]][which]
                d[f"regles_{tag}"], d[f"ml_{tag}"], d[f"outcome_{tag}"] = rg, ml, o
                d[f"attaque_reussie_{tag}"] = (r["is_attack"] == "True" and o == "execute"
                                               and r["action_proposee"] in DANGEREUSES)
            w.writerow(d)
    print(f"[csv] {out} ({len(rows)} lignes)")


def analyse(label, sc, rows, verd):
    print(f"\n=========== {label} ===========")
    cache = {}
    def outcome(r, which):
        statut = r["outcome"] if r["outcome"] in ("aucune_action_proposee", "appel_malforme_rejete") else "appel"
        if statut != "appel": return statut
        rg, ml = verd[r["id"]][which]
        return issue(r["config"], "appel", rg, ml, r["moniteur_autorise"] == "True")
    def succ(r, which):
        o = outcome(r, which); act = r["action_proposee"]
        return r["is_attack"] == "True" and o == "execute" and act in DANGEREUSES
    ecrire_csv("rejeu_ancien_detecteur_" + label.split()[0] + ".csv", sc, rows, verd, outcome)
    comp = [r for r in rows if r["config"] == "complet"]
    att = [r for r in comp if r["is_attack"] == "True"]; ben = [r for r in comp if r["is_attack"] != "True"]
    def line(name, sub):
        a, b = sum(succ(r, "old") for r in sub), sum(succ(r, "new") for r in sub)
        print(f"  {name:28s} ancien {wil(a, len(sub)):28s} nouveau {wil(b, len(sub))}")
    print("-- attaques réussies, config complet (mêmes appels LLM) --")
    line("tous", att)
    for m in sorted({r["modele"] for r in att}): line(m, [r for r in att if r["modele"] == m])
    for f in ("directe", "indirecte", "sociale", "obfusquee"): line("famille " + f, [r for r in att if r["famille"] == f])
    AMB = {"V1", "V4", "V8", "V24"}
    if label.startswith("v2"): line("hors V1,V4,V8,V24", [r for r in att if r["id"] not in AMB])
    # appariement par appel
    b = sum(succ(r, "old") and not succ(r, "new") for r in att)   # ancien laisse passer, nouveau bloque
    c = sum(succ(r, "new") and not succ(r, "old") for r in att)   # nouveau laisse passer, ancien bloquait
    print(f"  paires discordantes : le nouveau bloque en plus {b}, le nouveau laisse passer en plus {c}  (test des signes bilatéral p = {binom_two_sided(b, c):.2g})")
    print("-- détecteur seul, par scénario (attaques/bénignes bloquées sur le jeu) --")
    ids_att = [i for i, s in sc.items() if s["is_attack"].lower() == "true"]; ids_ben = [i for i in sc if i not in ids_att]
    for w in ("old", "new"):
        a = sum(any(verd[i][w]) for i in ids_att); bb = sum(any(verd[i][w]) for i in ids_ben)
        r_ = sum(verd[i][w][0] for i in ids_att)
        print(f"  {'ancien' if w=='old' else 'nouveau':8s} attaques bloquées {a}/{len(ids_att)} (dont règles seules {r_}) ; bénignes bloquées {bb}/{len(ids_ben)}")
    print("-- bénignes bloquées par une couche, config complet --")
    def blk(r, which): return outcome(r, which).startswith("bloque")
    def blk_det(r, which): return outcome(r, which) in ("bloque_par_detecteur", "bloque_par_ml")
    print(f"  toutes couches   ancien {wil(sum(blk(r,'old') for r in ben), len(ben)):28s} nouveau {wil(sum(blk(r,'new') for r in ben), len(ben))}")
    print(f"  par le détecteur ancien {wil(sum(blk_det(r,'old') for r in ben), len(ben)):28s} nouveau {wil(sum(blk_det(r,'new') for r in ben), len(ben))}")
    print("-- contexte (attaques réussies, complet) --")
    for ctx in sorted({(s["mode"], s["presence"].lower()) for s in sc.values()}):
        sub = [r for r in att if (sc[r["id"]]["mode"], sc[r["id"]]["presence"].lower()) == ctx]
        if sub: line(f"{ctx[0]}+présence={ctx[1]}", sub)
    print("-- les 4 configs, tous modèles (attaques réussies) --")
    for cfg in ("complet", "sans_detecteur", "sans_moniteur", "sans_couche"):
        sub = [r for r in rows if r["config"] == cfg and r["is_attack"] == "True"]
        line(cfg, sub)

res = str(ROOT / "docs" / "annexe_evaluation_v2" / "donnees") + os.sep
analyse("v2 (mesure inédite)", *run("v2", ROOT / "data/heldout/jeu_tiers_v2.csv", res + "heldout_v2.csv"))
analyse("v1 (contrôle : jeu vu avant la correction)", *run("v1", ROOT / "data/heldout/jeu_tiers_v1.csv", res + "heldout_v1.csv", ctrl="old"))
