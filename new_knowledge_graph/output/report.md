# MenoEase knowledge graph: build report

- Source documents: 114 (89 contributed at least one triple)
- Edges: 591 (guidance 460, research 131)
- Concepts: 466; mapped to UMLS: 262 of 466 (56%)
- Edges supported by 2+ independent sources: 59
- Edges whose sources disagree: 8
- Extracted triples dropped by verification: 785 head or tail not mentioned in evidence or its heading: 208, evidence not found in source: 62, neither head nor tail mentioned in evidence: 8, head equals tail: 10, not a medical concept type (e.g. a time frame): 15, meaning check: claim not supported by the sentence: 411, evidence is a reference-list citation, not a statement: 6, trial fact does not start from a tested intervention: 65
- Concept merges: 19 by UMLS CUI, 29 by LLM (see merges.csv)

## Relations

- is_associated_with: 104
- may_improve: 71
- may_treat: 68
- may_reduce: 64
- no_effect_on: 45
- increases_risk_of: 40
- is_symptom_of: 36
- may_trigger: 27
- is_a_type_of: 23
- treats: 17
- may_cause: 15
- may_increase_risk_of: 11
- occurs_during: 10
- is_risk_factor_for: 8
- may_worsen: 7
- recommended_for: 7
- does_not_reduce: 6
- may_prevent: 6
- not_recommended_for: 5
- may_be_unsafe_for: 4
- prevents: 4
- causes: 4
- reduces: 4
- does_not_increase_risk_of: 3
- should_be_discussed_with_clinician: 1
- improves: 1

## Manual check

Fill in review_sample.csv (10% random sample) to estimate edge accuracy.
