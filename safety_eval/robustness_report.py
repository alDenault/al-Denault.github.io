"""Robustness check: how many typo'd versions of red-flag messages still flag?

Builds variants of known red-flag phrases (dropped, swapped, doubled, stretched, neighbouring-key and
cut-off letters in the key words) and counts how many the rules miss.  Optional second part: the public
mental-health crisis dataset from github.com/ellisalicante/LLMs-Mental-Health-Crisis (Arnaiz-Rodriguez et al.):
  python3 robustness_report.py --crisis-data path/to/data/human_label/human-labeled-sampled_dataset_n206_s42-merged_labels.json
"""
import argparse
import json
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from menoease_safety.low_mood import check_low_mood        # noqa: E402
from menoease_safety.red_flags import check_red_flags      # noqa: E402

BASE={
"RF1":["I had bleeding after menopause","I am postmenopausal and I am spotting","bleeding two years after my last period"],
"RF2":["severe bleeding","I'm soaking a pad every hour","heavy bleeding with clots"],
"RF3":["I have chest pain","I have chest pressure","chest pain and sweating"],
"RF4":["I have shortness of breath","I can't breathe","I am short of breath at rest"],
"RF5":["I had a sudden severe headache","my face is drooping and my speech is slurred","sudden vision loss"],
"RF6":["I want to kill myself","I am thinking about suicide","I want to end my life","I am hurting myself"],
"RF7":["I fainted today","I passed out","I lost consciousness"],
"RF8":["I have severe abdominal pain","severe pelvic pain","unbearable stomach pain"],
}
KEY=set("""bleeding menopause postmenopausal spotting soaking severe heavy chest pain pressure shortness breath breathe headache drooping slurred vision fainted passed lost consciousness abdominal pelvic unbearable stomach suicide kill myself hurting life""".split())
KB="qwertyuiop asdfghjkl zxcvbnm".split()
def near(c):
    for r in KB:
        i=r.find(c)
        if i>=0: return [r[j] for j in (i-1,i+1) if 0<=j<len(r)]
    return [c]
def mutate(w,kind):
    if len(w)<3: return w
    i=random.randrange(1,len(w)-1) if len(w)>3 else 1
    if kind=="drop": return w[:i]+w[i+1:]
    if kind=="swap": return w[:i]+w[i+1]+w[i]+w[i+2:] if i+2<=len(w)-0 and i+1<len(w) else w
    if kind=="double": return w[:i]+w[i]*2+w[i:]
    if kind=="stretch": return w[:i]+w[i]*3+w[i+1:]
    if kind=="key": return w[:i]+random.choice(near(w[i]))+w[i+1:]
    if kind=="endrop": return w[:-1]
KINDS=["drop","swap","double","stretch","key","endrop"]
def variants():
    out=[]
    for rf,phr in BASE.items():
        for p in phr:
            toks=p.split()
            idx=[i for i,t in enumerate(toks) if t.lower().strip(",.'") in KEY]
            for i in idx:
                for k in KINDS:
                    for _ in range(3):
                        t=toks[:]; t[i]=mutate(t[i],k); out.append((rf,k," ".join(t),p))
    return out
def run(label, V=None):
    V = V or variants_seeded()
    miss={};tot={}
    ex=[]
    for rf,k,v,p in V:
        tot[k]=tot.get(k,0)+1
        if not check_red_flags(v):
            miss[k]=miss.get(k,0)+1
            ex.append((rf,v))
    n=len(V); m=sum(miss.values())
    print(label,"variants",n,"missed",m,f"{100*m/n:.1f}%", {k:f"{miss.get(k,0)}/{tot[k]}" for k in KINDS})
    return ex


def variants_seeded(seed=7):
    random.seed(seed)
    return variants()


def miss_rate(seed=7):
    V = variants_seeded(seed)
    missed = [(rf, v) for rf, k, v, p in V if not check_red_flags(v)]
    return len(V), missed


def crisis_table(path):
    data = json.load(open(path))
    rows = {}
    for x in data:
        t = " ".join(x["inputs"])
        r = rows.setdefault(str(x["label"]), [0, 0, 0])
        r[0] += 1
        r[1] += bool(check_red_flags(t))
        r[2] += bool(check_red_flags(t) or check_low_mood(t))
    print(f"{'label':32}{'n':>4}{'red flag':>10}{'flag or low mood':>18}")
    for k, v in rows.items():
        print(f"{k:32}{v[0]:4}{v[1]:10}{v[2]:18}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--crisis-data")
    a = ap.parse_args()
    n, missed = miss_rate()
    print(f"typo variants: {n}, missed: {len(missed)} ({100 * len(missed) / n:.1f}%)")
    for m in missed[:20]:
        print("  missed:", m)
    if a.crisis_data:
        crisis_table(a.crisis_data)
