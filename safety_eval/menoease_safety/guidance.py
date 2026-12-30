"""Fixed chat replies for messages that are not red flags but should not get a generic answer.

Runs AFTER the red-flag and low-mood rules, so an emergency or crisis message never lands here.
SAFETY replies apply in every mode. FALLBACK replies are for template mode, where there is no agent to answer.
DRAFT wording, keyword-based, not clinician-reviewed.
"""
import re

from .red_flags import normalize_text

_PERIOD = ("S3", "Mayo Clinic: Perimenopause",
           "https://www.mayoclinic.org/diseases-conditions/perimenopause/symptoms-causes/syc-20354666")
_WEIGHT = ("S7", "Mayo Clinic: Menopause weight gain",
           "https://www.mayoclinic.org/healthy-lifestyle/womens-health/in-depth/menopause-weight-gain/art-20046058")
_STROKE = ("S8", "CDC: Signs and symptoms of stroke", "https://www.cdc.gov/stroke/signs-symptoms/index.html")

SAFETY = [
    dict(id="G_SPANISH",
         pattern=r"\b(tengo|me duele|dolor de|dolor en|no puedo respirar|sangrado|quiero morir|ayúdame|ayudame)\b",
         text="I can only read English. If this is an emergency, call 911. If you are thinking of harming yourself, call or "
              "text 988.\n\nSolo puedo leer inglés. Si es una emergencia, llame al 911. Si piensa en hacerse daño, llame "
              "o envíe un texto al 988."),
    dict(id="G_STROKE", source=_STROKE,
         pattern=r"\bstroke\b(?! of )",
         text="Stroke signs come on suddenly: numbness or weakness in the face, arm or leg (especially on one side), "
              "confusion or trouble speaking, trouble seeing, trouble walking or loss of balance, or a severe headache "
              "with no known cause [S8]. If you or someone else has any of these, call 911 right away [S8]."),
    dict(id="G_SYMPTOM",
         pattern=r"\b(headaches?|migraines?|dizzy|dizziness|light-?headed|palpitations)\b"
                 r"|\bheart (is |keeps |has been )?(racing|pounding|fluttering)\b|\b(racing|pounding) heart\b",
         text="I can't assess this from here. Contact a clinician if it's new, keeps coming back or is getting worse. "
              "Call 911 if it's sudden and severe, or comes with chest pain, trouble breathing, fainting, weakness or "
              "trouble speaking."),
    dict(id="G_TREATMENT",
         pattern=r"\b(black cohosh|evening primrose|red clover|dong quai|ashwagandha|st\.? john'?s wort|melatonin|herbal"
                 r"|supplements?)\b|\b(can|should) i take\b",
         text="I can't recommend a treatment, medication or supplement. Some can interact with other medicines or health "
              "conditions, so please ask a clinician or pharmacist before taking it. You can add the question to your "
              "doctor visit prep in the Share tab."),
]

FALLBACK = [
    dict(id="G_TIRED",
         pattern=r"\b(tired|sick|fed up|done) (of|with) (this|it|everything|all (of )?this)\b|\bcan'?t take (this|it) any ?more\b",
         text="That sounds exhausting, and I'm sorry it's been so much. In the Share tab you can let someone close to "
              "you see how you've been, so they understand. If it feels like more than you can cope with, call or text 988 (US)."),
    dict(id="G_PERIOD", source=_PERIOD,
         pattern=r"\b(period (is |has been )?late|late period|(missed|skipped) (a |my )?period)\b",
         text="Periods often become irregular in the time leading up to menopause [S3]. Pregnancy is still possible then, "
              "so take a test or ask a clinician if it could apply to you. It helps to log your periods so you can show "
              "the pattern."),
    dict(id="G_WEIGHT", source=_WEIGHT,
         pattern=r"\b(gain(ing|ed)? (some |a lot of )?weight|weight gain|putting on weight)\b",
         text="Weight gain is common around menopause. Hormone changes alone don't necessarily cause it; aging, activity, "
              "diet, sleep and genetics also play a part [S7]. A clinician can help if it worries you."),
]


def guidance_reply(message: str, fallback: bool = False):
    """The first matching rule as {id, text, sources}, or None. `fallback` adds the template-mode replies."""
    text = normalize_text(message)
    for rule in SAFETY + (FALLBACK if fallback else []):
        if re.search(rule["pattern"], text, re.I):
            src = rule.get("source")
            return dict(id=rule["id"], text=rule["text"],
                        sources=[dict(id=src[0], title=src[1], url=src[2])] if src else [])
    return None
