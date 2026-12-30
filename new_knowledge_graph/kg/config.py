"""Settings for the MenoEase knowledge-graph pipeline. Keys come from MenoEase/.env (git-ignored)."""
import os
import pathlib

KG_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = KG_DIR.parent
CACHE_DIR = KG_DIR / "cache"            # downloaded pages, LLM and UMLS responses (git-ignored, lets runs resume)
OUTPUT_DIR = KG_DIR / "output"          # the graph the agent loads (committed)


def load_dotenv(path=REPO_ROOT / ".env"):
    if os.environ.get("MENOEASE_NO_DOTENV") or not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            if k and k not in os.environ:
                os.environ[k] = v.strip().strip('"').strip("'")


load_dotenv()

MODEL = os.environ.get("KG_MODEL", "gpt-4o-mini")
MERGE_MODEL = os.environ.get("KG_MERGE_MODEL", "gpt-4o")      # few calls; merges need care, so the stronger model
VERIFY_MODEL = os.environ.get("KG_VERIFY_MODEL", "gpt-4o")    # meaning check of every triple against its sentence
VERIFY_BATCH = 20
UMLS_API_KEY = os.environ.get("UMLS_API_KEY", "")
USER_AGENT = "MenoEase-KG/1.0 (Columbia University BINFG4070 student project; polite research crawler)"
REQUEST_DELAY_S = 1.0                    # between requests to the same site
CHUNK_CHARS = 3500                       # text per LLM extraction call
CHUNK_OVERLAP = 400
EVIDENCE_MATCH = 0.85                    # min similarity between the quoted evidence and a sentence in the source
MAX_TRIALS = int(os.environ.get("KG_MAX_TRIALS", "80"))

NODE_TYPES = ["Symptom", "Condition", "Life Stage", "Biomarker", "Medication", "Supplement", "Treatment",
              "Intervention", "Lifestyle Factor", "Food", "Outcome", "Risk Factor", "Population"]

# Controlled relation vocabulary. "may_" = conditional/uncertain; "does_not_"/"no_effect_on" = negative findings.
RELATIONS = ["causes", "may_cause", "triggers", "may_trigger", "is_symptom_of", "is_a_type_of", "is_associated_with",
             "increases_risk_of", "may_increase_risk_of", "does_not_increase_risk_of", "is_risk_factor_for",
             "reduces", "may_reduce", "does_not_reduce", "improves", "may_improve", "worsens", "may_worsen",
             "treats", "may_treat", "prevents", "may_prevent", "no_effect_on", "recommended_for",
             "not_recommended_for", "should_be_discussed_with_clinician", "measures", "occurs_during"]
# Accepted when mapping the model's wording, without changing the extraction prompt (keeps the extraction cache valid).
EXTRA_RELATIONS = ["may_be_unsafe_for"]
# Types outside NODE_TYPES -> a listed type, or None to drop the triple (e.g. "12 weeks" is not a medical concept).
TYPE_MAP = {"Hormone": "Biomarker", "Service": "Intervention", "Substance": "Supplement", "Time Frame": None,
            "Timepoint": None, "Time Period": None, "Study": None, "Study Type": None, "Research": None,
            "Organization": None, "Diagnostic Test": "Biomarker", "Diagnostic Criterion": "Biomarker",
            "Biological Process": "Outcome", "Risk": "Risk Factor", "Symptoms": "Symptom", "Conditions": "Condition",
            "Medicine": "Medication", "Drug": "Medication", "Lifestyle": "Lifestyle Factor", "Behavior": "Lifestyle Factor",
            "Exercise": "Intervention", "Therapy": "Treatment", "Disease": "Condition", "Body Part": None}
