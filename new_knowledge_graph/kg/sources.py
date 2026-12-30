"""Where the knowledge comes from.

GUIDANCE layer: public health pages from government / international health bodies. These are consensus summaries
written for the public, so the agent may use them in normal answers (cited).
RESEARCH layer: completed interventional menopause trials with posted results on ClinicalTrials.gov, ALL results
(not only significant ones). The agent only uses these when asked about research, framed as single-study findings.

Edit GUIDANCE_PAGES to add or remove pages. Mayo Clinic is not included: its terms of use restrict automated copying.
Pages that disallow crawlers in robots.txt are skipped automatically.
"""

GUIDANCE_PAGES = [
    # (publisher, url)
    ("World Health Organization", "https://www.who.int/news-room/fact-sheets/detail/menopause"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/menopause.html"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/ency/article/000894.htm"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/ency/patientinstructions/000392.htm"),
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/menopause-symptoms-and-relief"),
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/menopause-treatment"),
    ("NCCIH (NIH)", "https://www.nccih.nih.gov/health/menopausal-symptoms-in-depth"),
    ("U.S. Food and Drug Administration", "https://www.fda.gov/consumers/womens-health-topics/menopause"),
    ("Centers for Disease Control and Prevention", "https://www.cdc.gov/sleep/about/index.html"),
    ("NHS", "https://www.nhs.uk/conditions/menopause/symptoms/"),
    ("NHS", "https://www.nhs.uk/conditions/menopause/things-you-can-do/"),
    ("NHS", "https://www.nhs.uk/conditions/menopause/treatment/"),
    ("NICE", "https://www.nice.org.uk/guidance/ng23/informationforpublic"),
    ("NHS", "https://www.nhs.uk/medicines/hormone-replacement-therapy-hrt/"),
    ("NHS", "https://www.nhs.uk/medicines/hormone-replacement-therapy-hrt/benefits-and-risks-of-hormone-replacement-therapy-hrt/"),
    ("NICHD (NIH)", "https://www.nichd.nih.gov/health/topics/menopause/conditioninfo/faqs"),
    ("NICHD (NIH)", "https://www.nichd.nih.gov/health/topics/menopause/more_information/other-faqs"),
    ("NCCIH (NIH)", "https://www.nccih.nih.gov/health/black-cohosh"),
    ("NCCIH (NIH)", "https://www.nccih.nih.gov/health/soy"),
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/early-or-premature-menopause"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/osteoporosis.html"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/insomnia.html"),
    ("MedlinePlus (NLM)", "https://medlineplus.gov/hormonereplacementtherapy.html"),
    ("Australian Government Department of Health", "https://www.health.gov.au/perimenopause/managing-symptoms"),
    ("Better Health Channel (Victoria State Government)", "https://www.betterhealth.vic.gov.au/health/conditionsandtreatments/menopause"),
    # from the first graph's web sources (BINFG4003 paper, Supplementary Table 3); landing pages, Cleveland Clinic and the
    # JAMA article are left out (navigation-only pages / clinic terms of use / journal article rather than guidance)
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/menopause-basics"),
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/menopause-and-your-health"),
    ("Office on Women's Health (HHS)", "https://womenshealth.gov/menopause/menopause-and-sexuality"),
    ("NICHD (NIH)", "https://www.nichd.nih.gov/health/topics/menopause/conditioninfo/symptoms"),
    ("MyMenoplan (NIA-funded)", "https://mymenoplan.org/mood-depression-anxiety"),
    ("MyMenoplan (NIA-funded)", "https://mymenoplan.org/symptoms-landing-page"),
    ("National Heart, Lung, and Blood Institute (NIH)", "https://www.nhlbi.nih.gov/science/womens-health-initiative-whi"),
    ("Centers for Disease Control and Prevention", "https://www.cdc.gov/womens-health/features/menopause-womens-health-and-work.html"),
    # added to replace pages that failed (NIA refuses crawlers; NICE page moved; SWAN page only links to PDFs)
    ("NIH News in Health", "https://newsinhealth.nih.gov/2024/10/managing-menopause"),
    ("The Menopause Society", "https://menopause.org/patient-education/menopause-topics/hot-flashes"),
    ("NIH Office of Research on Women's Health", "https://orwh.od.nih.gov/menopause-midlife-health"),
    ("NIH Office of Research on Women's Health", "https://discoverwhr.nih.gov/research/menopause"),
    ("NHS inform (Scotland)", "https://www.nhsinform.scot/healthy-living/womens-health/middle-years-around-25-to-50-years/menopause/signs-and-symptoms"),
    ("Australian Government Department of Health", "https://www.health.gov.au/perimenopause/understanding/symptoms"),
]

# Not used, and why (documented in output/SOURCES.md):
EXCLUDED = [
    ("Mayo Clinic", "https://www.mayoclinic.org/", "terms of use restrict automated copying"),
    ("Cleveland Clinic", "https://my.clevelandclinic.org/", "terms of use restrict automated copying"),
    ("National Institute on Aging (NIH)", "https://www.nia.nih.gov/health/menopause", "site refuses automated requests (HTTP 405); not worked around"),
    ("JAMA", "https://jamanetwork.com/", "journal article, not public guidance"),
    ("SWAN fact sheets", "https://www.swanstudy.org/fact-sheets", "page only links to PDF files; SWAN data are used directly through the SWAN database instead"),
]

TRIAL_QUERY = {
    "query.cond": "menopause OR menopausal OR postmenopausal OR perimenopause OR climacteric OR \"hot flashes\" OR vasomotor",
    "filter.overallStatus": "COMPLETED",
    "pageSize": "100",
    "format": "json",
}
CTGOV_API = "https://clinicaltrials.gov/api/v2/studies"
