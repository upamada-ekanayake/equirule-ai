#!/usr/bin/env python3
"""Generate the EquiRule AI synthetic multilingual policy-consistency dataset.

The dataset is built for the Adaption Labs ($200 Adaption Cash Prizes)
experiment. It contains 60 curated, clearly labeled SYNTHETIC clause pairs
across English (en), Sinhala (si) and Tamil (ta):

- 20 pairs for en-si, 20 for en-ta, 20 for si-ta
- 15 EQUIVALENT
- 15 BOUNDARY_MISMATCH
- 10 THRESHOLD_MISMATCH
- 10 NEGATION_CONFLICT
- 10 MISSING_OR_EXTRA_CONDITION

Every clause pair is synthetic. None of the pairs is copied from a real
policy document, and none is a real translation error found in Sri Lanka.

Outputs (deterministic, UTF-8, no BOM):
- data/adaption_policy_pairs.jsonl
- data/adaption_policy_pairs.csv

Usage (from the project root):
    backend/.venv/Scripts/python.exe scripts/generate_adaption_dataset.py
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
JSONL_PATH = DATA_DIR / "adaption_policy_pairs.jsonl"
CSV_PATH = DATA_DIR / "adaption_policy_pairs.csv"

FIELDS: tuple[str, ...] = (
    "id",
    "domain",
    "lang_a",
    "lang_b",
    "clause_a",
    "clause_b",
    "label",
    "severity",
    "expected_rule_diff",
    "explanation",
    "is_synthetic",
)

LABELS: tuple[str, ...] = (
    "EQUIVALENT",
    "BOUNDARY_MISMATCH",
    "THRESHOLD_MISMATCH",
    "NEGATION_CONFLICT",
    "MISSING_OR_EXTRA_CONDITION",
)

LANGUAGE_PAIRS: dict[str, tuple[str, str]] = {
    "en-si": ("en", "si"),
    "en-ta": ("en", "ta"),
    "si-ta": ("si", "ta"),
}

SEVERITY_BY_LABEL: dict[str, str] = {
    "EQUIVALENT": "none",
    "BOUNDARY_MISMATCH": "high",
    "THRESHOLD_MISMATCH": "high",
    "NEGATION_CONFLICT": "critical",
    "MISSING_OR_EXTRA_CONDITION": "medium",
}

EXPECTED_LABEL_COUNTS: dict[str, int] = {
    "EQUIVALENT": 15,
    "BOUNDARY_MISMATCH": 15,
    "THRESHOLD_MISMATCH": 10,
    "NEGATION_CONFLICT": 10,
    "MISSING_OR_EXTRA_CONDITION": 10,
}

EXPECTED_PAIR_COUNTS: dict[str, int] = {"en-si": 20, "en-ta": 20, "si-ta": 20}

# ---------------------------------------------------------------------------
# Curated synthetic clause pairs.
#
# Wording conventions used in the non-English clauses:
#   Sinhala: "X ට අඩු" = strictly less than X; "X හෝ ඊට අඩු" = X or less;
#            "X ට වැඩි" = strictly greater than X; "X හෝ ඊට වැඩි" = X or more.
#   Tamil:   "X-க்குக் குறைவாக" = strictly less than X;
#            "X அல்லது அதற்குக் குறைவாக" = X or less;
#            "X-க்கு மேலாக" = strictly greater than X;
#            "X வயதுக்கு மேற்பட்டவராக" = strictly older than X.
# ---------------------------------------------------------------------------

ENTRIES: list[dict[str, str]] = [
    # ------------------------------------------------------------------
    # EN - SI (20): 5 EQUIVALENT, 5 BOUNDARY, 3 THRESHOLD, 3 NEGATION, 4 MISSING_EXTRA
    # ------------------------------------------------------------------
    {
        "pair": "en-si",
        "domain": "scholarship",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must be below 24 years of age.",
        "clause_b": "අයදුම්කරුවන්ගේ වයස අවුරුදු 23 හෝ ඊට අඩු විය යුතුය.",
        "expected_rule_diff": "none (A: age < 24; B: age <= 23; equivalent for integer age)",
        "explanation": "Both clauses reject exactly the same integer ages. Below 24 in whole years is the same as 23 or younger, so the rewrites are logically equivalent.",
    },
    {
        "pair": "en-si",
        "domain": "financial_aid",
        "label": "EQUIVALENT",
        "clause_a": "Annual family income must not exceed LKR 500,000.",
        "clause_b": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 නොඉක්මවිය යුතුය.",
        "expected_rule_diff": "none (both: annual_family_income <= 500000)",
        "explanation": "The Sinhala clause uses the standard \"must not exceed\" wording. It encodes the same inclusive upper bound of LKR 500,000 as the English clause.",
    },
    {
        "pair": "en-si",
        "domain": "university_admission",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must have passed the G.C.E. Advanced Level examination.",
        "clause_b": "අයදුම්කරුවන් උසස් පෙළ විභාගය සමත් වී තිබිය යුතුය.",
        "expected_rule_diff": "none (both: passed_advanced_level == true)",
        "explanation": "A direct paraphrase with no change in meaning. Both versions require a pass in the G.C.E. Advanced Level examination.",
    },
    {
        "pair": "en-si",
        "domain": "recruitment",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must not be employed in the public service at the time of application.",
        "clause_b": "අයදුම්පත් කිරීමේ වේලාවේ අයදුම්කරුවන් රාජ්‍ය සේවයේ රැකියාවක නිරත නොවිය යුතුය.",
        "expected_rule_diff": "none (both: employed_in_public_service == false)",
        "explanation": "Word order and phrasing differ, but both clauses prohibit public-service employment at the time of application.",
    },
    {
        "pair": "en-si",
        "domain": "deadline",
        "label": "EQUIVALENT",
        "clause_a": "Applications must be submitted on or before 31 December 2026.",
        "clause_b": "අයදුම්පත් 2026 දෙසැම්බර් 31 දිනට හෝ ඊට පෙර භාර දිය යුතුය.",
        "expected_rule_diff": "none (both: application_date <= 2026-12-31)",
        "explanation": "Both clauses set the same inclusive deadline. The Sinhala wording \"on that date or before\" matches \"on or before\".",
    },
    {
        "pair": "en-si",
        "domain": "scholarship",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must be below 24 years of age.",
        "clause_b": "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 හෝ ඊට අඩු විය යුතුය.",
        "expected_rule_diff": "A: age < 24; B: age <= 24 (witness age = 24 is eligible only under B)",
        "explanation": "The English clause excludes age 24 (strict <), but the Sinhala clause says \"24 or younger\" (inclusive <=). An applicant aged exactly 24 gets a different outcome.",
    },
    {
        "pair": "en-si",
        "domain": "financial_aid",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Annual family income must be less than LKR 500,000.",
        "clause_b": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 නොඉක්මවිය යුතුය.",
        "expected_rule_diff": "A: annual_family_income < 500000; B: annual_family_income <= 500000 (witness income = 500000)",
        "explanation": "The English clause is strict, while \"must not exceed\" in Sinhala includes LKR 500,000 itself. A family earning exactly LKR 500,000 is eligible only under the Sinhala version.",
    },
    {
        "pair": "en-si",
        "domain": "recruitment",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must be at least 18 years of age.",
        "clause_b": "අයදුම්කරුවන්ගේ වයස අවුරුදු 18 ට වැඩි විය යුතුය.",
        "expected_rule_diff": "A: age >= 18; B: age > 18 (witness age = 18 is eligible only under A)",
        "explanation": "\"At least 18\" includes age 18, but the Sinhala clause \"strictly more than 18\" excludes it. An applicant aged exactly 18 gets a different outcome.",
    },
    {
        "pair": "en-si",
        "domain": "university_admission",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must have a GPA of at least 2.5.",
        "clause_b": "අයදුම්කරුවන්ගේ GPA 2.5 ට වැඩි විය යුතුය.",
        "expected_rule_diff": "A: gpa >= 2.5; B: gpa > 2.5 (witness gpa = 2.5 is eligible only under A)",
        "explanation": "The inclusive minimum in English becomes a strict lower bound in Sinhala. A GPA of exactly 2.5 is accepted only under the English clause.",
    },
    {
        "pair": "en-si",
        "domain": "deadline",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applications must be submitted on or before 31 December 2026.",
        "clause_b": "අයදුම්පත් 2026 දෙසැම්බර් 31 ට පෙර භාර දිය යුතුය.",
        "expected_rule_diff": "A: application_date <= 2026-12-31; B: application_date < 2026-12-31 (witness date = 2026-12-31)",
        "explanation": "The Sinhala clause says \"before 31 December\", so applications submitted on 31 December itself are rejected. The English clause accepts them.",
    },
    {
        "pair": "en-si",
        "domain": "financial_aid",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Annual family income must not exceed LKR 500,000.",
        "clause_b": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 600,000 නොඉක්මවිය යුතුය.",
        "expected_rule_diff": "A: annual_family_income <= 500000; B: annual_family_income <= 600000",
        "explanation": "The income ceiling is different (LKR 500,000 vs LKR 600,000). Families earning between those amounts qualify only under the Sinhala version.",
    },
    {
        "pair": "en-si",
        "domain": "scholarship",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Selected scholars receive LKR 10,000 per month.",
        "clause_b": "තෝරාගත් ශිෂ්‍යයන්ට මාසිකව රු. 12,000 ක් ලැබේ.",
        "expected_rule_diff": "A: monthly_stipend == 10000; B: monthly_stipend == 12000",
        "explanation": "The monthly stipend amount differs between the versions (LKR 10,000 vs LKR 12,000).",
    },
    {
        "pair": "en-si",
        "domain": "deadline",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Applications must be submitted on or before 30 November 2026.",
        "clause_b": "අයදුම්පත් 2026 දෙසැම්බර් 15 දිනට හෝ ඊට පෙර භාර දිය යුතුය.",
        "expected_rule_diff": "A: application_date <= 2026-11-30; B: application_date <= 2026-12-15",
        "explanation": "The closing dates do not match (30 November 2026 vs 15 December 2026). Applicants submitting between those dates are accepted only under the Sinhala version.",
    },
    {
        "pair": "en-si",
        "domain": "scholarship",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not have previously received the Mahapola Scholarship.",
        "clause_b": "අයදුම්කරුවන් මීට පෙර මහපොළ ශිෂ්‍යත්වය ලබා තිබිය යුතුය.",
        "expected_rule_diff": "A: previous_mahapola == false; B: previous_mahapola == true (polarity flipped)",
        "explanation": "The English clause disqualifies previous recipients, while the Sinhala clause requires previous receipt. The negation is reversed.",
    },
    {
        "pair": "en-si",
        "domain": "recruitment",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not be currently employed.",
        "clause_b": "අයදුම්කරුවන් රැකියාවක නිරත විය යුතුය.",
        "expected_rule_diff": "A: currently_employed == false; B: currently_employed == true (polarity flipped)",
        "explanation": "The Sinhala clause requires current employment, which is the opposite of the English condition.",
    },
    {
        "pair": "en-si",
        "domain": "financial_aid",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not be recipients of any other scholarship.",
        "clause_b": "අයදුම්කරුවන් වෙනත් ශිෂ්‍යත්වයක් ලබන්නන් විය යුතුය.",
        "expected_rule_diff": "A: holds_other_scholarship == false; B: holds_other_scholarship == true (polarity flipped)",
        "explanation": "The English clause bars holders of another scholarship; the Sinhala clause requires them. The polarity is reversed.",
    },
    {
        "pair": "en-si",
        "domain": "scholarship",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must be below 24 years of age and must not have previously received the Mahapola Scholarship.",
        "clause_b": "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 ට අඩු විය යුතුය.",
        "expected_rule_diff": "B omits previous_mahapola == false",
        "explanation": "The Sinhala clause keeps the age rule but drops the condition that the applicant must not have received the Mahapola Scholarship before.",
    },
    {
        "pair": "en-si",
        "domain": "university_admission",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must have passed the G.C.E. Advanced Level examination.",
        "clause_b": "අයදුම්කරුවන් උසස් පෙළ විභාගය සමත් වී තිබිය යුතු අතර ගණිතය අනිවාර්ය විෂයයක් ලෙස සමත් වී තිබිය යුතුය.",
        "expected_rule_diff": "B adds mathematics_pass == true",
        "explanation": "The Sinhala clause adds an extra requirement: the applicant must also have passed Mathematics as a compulsory subject.",
    },
    {
        "pair": "en-si",
        "domain": "recruitment",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must be citizens of Sri Lanka and must not be over 45 years of age.",
        "clause_b": "අයදුම්කරුවන් ශ්‍රී ලංකා පුරවැසියන් විය යුතුය.",
        "expected_rule_diff": "B omits age <= 45",
        "explanation": "The Sinhala clause keeps the citizenship condition but drops the maximum age of 45.",
    },
    {
        "pair": "en-si",
        "domain": "fees",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "The application fee is LKR 1,000 and is non-refundable.",
        "clause_b": "අයදුම්පත් ගාස්තුව රු. 1,000 ක් වන අතර එය ආපසු නොගෙවේ. ගාස්තුව භාර දිය යුත්තේ බැංකුවකින් පමණි.",
        "expected_rule_diff": "B adds payment_channel == bank_only",
        "explanation": "The Sinhala clause keeps the fee amount and the no-refund rule, but adds a payment condition: the fee must be paid only through a bank.",
    },
    # ------------------------------------------------------------------
    # EN - TA (20): 5 EQUIVALENT, 5 BOUNDARY, 4 THRESHOLD, 3 NEGATION, 3 MISSING_EXTRA
    # ------------------------------------------------------------------
    {
        "pair": "en-ta",
        "domain": "scholarship",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must be below 24 years of age.",
        "clause_b": "விண்ணப்பதாரர்கள் 23 வயது அல்லது அதற்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "none (A: age < 24; B: age <= 23; equivalent for integer age)",
        "explanation": "Both clauses accept the same integer ages. \"Below 24\" in completed years equals \"23 or younger\".",
    },
    {
        "pair": "en-ta",
        "domain": "financial_aid",
        "label": "EQUIVALENT",
        "clause_a": "Annual family income must not exceed LKR 500,000.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 500,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "none (both: annual_family_income <= 500000)",
        "explanation": "The Tamil clause \"must not exceed LKR 500,000\" encodes the same inclusive ceiling as the English clause.",
    },
    {
        "pair": "en-ta",
        "domain": "university_admission",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must have passed the G.C.E. Advanced Level examination.",
        "clause_b": "விண்ணப்பதாரர்கள் உயர்தரப் பரீட்சையில் (G.C.E. A/L) தேர்ச்சி பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "none (both: passed_advanced_level == true)",
        "explanation": "A paraphrase with an added acronym only. Both clauses require a pass in the G.C.E. Advanced Level examination.",
    },
    {
        "pair": "en-ta",
        "domain": "recruitment",
        "label": "EQUIVALENT",
        "clause_a": "Applicants must not be employed in the public service at the time of application.",
        "clause_b": "விண்ணப்பிக்கும் நேரத்தில் விண்ணப்பதாரர்கள் அரச சேவையில் வேலையில் இருக்கக் கூடாது.",
        "expected_rule_diff": "none (both: employed_in_public_service == false)",
        "explanation": "The word order differs, but both clauses forbid public-service employment at the time of application.",
    },
    {
        "pair": "en-ta",
        "domain": "deadline",
        "label": "EQUIVALENT",
        "clause_a": "Applications must be submitted on or before 31 December 2026.",
        "clause_b": "விண்ணப்பங்கள் 2026 டிசம்பர் 31 அல்லது அதற்கு முன்னர் சமர்ப்பிக்கப்பட வேண்டும்.",
        "expected_rule_diff": "none (both: application_date <= 2026-12-31)",
        "explanation": "Both clauses state the same inclusive deadline of 31 December 2026.",
    },
    {
        "pair": "en-ta",
        "domain": "scholarship",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must be below 24 years of age.",
        "clause_b": "விண்ணப்பதாரர்கள் 24 வயது அல்லது அதற்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: age < 24; B: age <= 24 (witness age = 24 is eligible only under B)",
        "explanation": "The English clause excludes age 24, but the Tamil clause says \"24 or younger\". An applicant aged exactly 24 gets a different outcome.",
    },
    {
        "pair": "en-ta",
        "domain": "financial_aid",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Annual family income must be less than LKR 500,000.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 500,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: annual_family_income < 500000; B: annual_family_income <= 500000 (witness income = 500000)",
        "explanation": "The English clause is strict, while the Tamil \"not exceeding\" clause includes LKR 500,000. A family earning exactly LKR 500,000 is eligible only under the Tamil version.",
    },
    {
        "pair": "en-ta",
        "domain": "recruitment",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must be at least 18 years of age.",
        "clause_b": "விண்ணப்பதாரர்கள் 18 வயதுக்கு மேற்பட்டவராக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: age >= 18; B: age > 18 (witness age = 18 is eligible only under A)",
        "explanation": "\"At least 18\" includes age 18, but the Tamil clause \"older than 18\" excludes it.",
    },
    {
        "pair": "en-ta",
        "domain": "university_admission",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applicants must have a GPA of at least 2.5.",
        "clause_b": "விண்ணப்பதாரர்களின் GPA 2.5-க்கு மேலாக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: gpa >= 2.5; B: gpa > 2.5 (witness gpa = 2.5 is eligible only under A)",
        "explanation": "The inclusive minimum in English becomes a strict lower bound in Tamil. A GPA of exactly 2.5 is accepted only under the English clause.",
    },
    {
        "pair": "en-ta",
        "domain": "fees",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "Applications received after 31 December 2026 must pay a late fee of LKR 500.",
        "clause_b": "2026 டிசம்பர் 31 அல்லது அதற்கு முன்னர் பெறப்படும் விண்ணப்பங்களுக்கு தாமத கட்டணம் ரூ. 500 செலுத்த வேண்டும்.",
        "expected_rule_diff": "A: late_fee applies when received_date > 2026-12-31; B: late_fee applies when received_date <= 2026-12-31 (witness date = 2026-12-31)",
        "explanation": "The Tamil clause applies the late fee to applications received on or before 31 December, which is the reverse of the English clause.",
    },
    {
        "pair": "en-ta",
        "domain": "financial_aid",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Annual family income must not exceed LKR 500,000.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 600,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: annual_family_income <= 500000; B: annual_family_income <= 600000",
        "explanation": "The income ceiling differs (LKR 500,000 vs LKR 600,000). Families earning between those amounts qualify only under the Tamil version.",
    },
    {
        "pair": "en-ta",
        "domain": "scholarship",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Selected scholars receive LKR 10,000 per month.",
        "clause_b": "தேர்ந்தெடுக்கப்பட்ட மாணவர்களுக்கு மாதம் ரூ. 12,000 வழங்கப்படும்.",
        "expected_rule_diff": "A: monthly_stipend == 10000; B: monthly_stipend == 12000",
        "explanation": "The monthly stipend amount differs between the versions (LKR 10,000 vs LKR 12,000).",
    },
    {
        "pair": "en-ta",
        "domain": "recruitment",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Applicants must not be over 45 years of age.",
        "clause_b": "விண்ணப்பதாரர்கள் 40 வயதுக்கு மேற்பட்டவராக இருக்கக் கூடாது.",
        "expected_rule_diff": "A: age <= 45; B: age <= 40",
        "explanation": "The maximum age is different (45 vs 40). Applicants aged 41 to 45 qualify only under the English version.",
    },
    {
        "pair": "en-ta",
        "domain": "deadline",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "Applications must be submitted on or before 30 November 2026.",
        "clause_b": "விண்ணப்பங்கள் 2026 டிசம்பர் 15 அல்லது அதற்கு முன்னர் சமர்ப்பிக்கப்பட வேண்டும்.",
        "expected_rule_diff": "A: application_date <= 2026-11-30; B: application_date <= 2026-12-15",
        "explanation": "The closing dates do not match (30 November 2026 vs 15 December 2026).",
    },
    {
        "pair": "en-ta",
        "domain": "scholarship",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not have previously received the Mahapola Scholarship.",
        "clause_b": "விண்ணப்பதாரர்கள் இதற்கு முன்பு மஹபொல புலமைப்பரிசிலைப் பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "A: previous_mahapola == false; B: previous_mahapola == true (polarity flipped)",
        "explanation": "The English clause disqualifies previous recipients, while the Tamil clause requires previous receipt.",
    },
    {
        "pair": "en-ta",
        "domain": "recruitment",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not be currently employed.",
        "clause_b": "விண்ணப்பதாரர்கள் தற்போது வேலையில் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: currently_employed == false; B: currently_employed == true (polarity flipped)",
        "explanation": "The Tamil clause requires current employment, which is the opposite of the English condition.",
    },
    {
        "pair": "en-ta",
        "domain": "financial_aid",
        "label": "NEGATION_CONFLICT",
        "clause_a": "Applicants must not hold another scholarship at the same time.",
        "clause_b": "விண்ணப்பதாரர்கள் அதே நேரத்தில் வேறொரு புலமைப்பரிசிலையும் பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "A: holds_other_scholarship == false; B: holds_other_scholarship == true (polarity flipped)",
        "explanation": "The English clause bars another scholarship at the same time; the Tamil clause requires one.",
    },
    {
        "pair": "en-ta",
        "domain": "scholarship",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must be below 24 years of age and must not have previously received the Mahapola Scholarship.",
        "clause_b": "விண்ணப்பதாரர்கள் 24 வயதுக்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "B omits previous_mahapola == false",
        "explanation": "The Tamil clause keeps the age rule but drops the condition on previous receipt of the Mahapola Scholarship.",
    },
    {
        "pair": "en-ta",
        "domain": "university_admission",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must have passed the G.C.E. Advanced Level examination.",
        "clause_b": "விண்ணப்பதாரர்கள் உயர்தரப் பரீட்சையில் தேர்ச்சி பெற்றிருக்க வேண்டும் மற்றும் கணிதத்தில் தேர்ச்சி பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "B adds mathematics_pass == true",
        "explanation": "The Tamil clause adds an extra requirement: the applicant must also have passed Mathematics.",
    },
    {
        "pair": "en-ta",
        "domain": "recruitment",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "Applicants must be citizens of Sri Lanka and must not be over 45 years of age.",
        "clause_b": "விண்ணப்பதாரர்கள் இலங்கைக் குடிமக்களாக இருக்க வேண்டும்.",
        "expected_rule_diff": "B omits age <= 45",
        "explanation": "The Tamil clause keeps the citizenship condition but drops the maximum age of 45.",
    },
    # ------------------------------------------------------------------
    # SI - TA (20): 5 EQUIVALENT, 5 BOUNDARY, 3 THRESHOLD, 4 NEGATION, 3 MISSING_EXTRA
    # ------------------------------------------------------------------
    {
        "pair": "si-ta",
        "domain": "scholarship",
        "label": "EQUIVALENT",
        "clause_a": "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 ට අඩු විය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் 23 வயது அல்லது அதற்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "none (A: age < 24; B: age <= 23; equivalent for integer age)",
        "explanation": "Both clauses accept the same integer ages. \"Below 24\" in completed years equals \"23 or younger\".",
    },
    {
        "pair": "si-ta",
        "domain": "financial_aid",
        "label": "EQUIVALENT",
        "clause_a": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 නොඉක්මවිය යුතුය.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 500,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "none (both: annual_family_income <= 500000)",
        "explanation": "Both versions use the \"must not exceed\" wording and encode the same inclusive ceiling of LKR 500,000.",
    },
    {
        "pair": "si-ta",
        "domain": "university_admission",
        "label": "EQUIVALENT",
        "clause_a": "අයදුම්කරුවන් උසස් පෙළ විභාගය සමත් වී තිබිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் உயர்தரப் பரீட்சையில் தேர்ச்சி பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "none (both: passed_advanced_level == true)",
        "explanation": "A direct cross-language paraphrase. Both clauses require a pass in the G.C.E. Advanced Level examination.",
    },
    {
        "pair": "si-ta",
        "domain": "recruitment",
        "label": "EQUIVALENT",
        "clause_a": "අයදුම්පත් කිරීමේ වේලාවේ අයදුම්කරුවන් රාජ්‍ය සේවයේ රැකියාවක නිරත නොවිය යුතුය.",
        "clause_b": "விண்ணப்பிக்கும் நேரத்தில் விண்ணப்பதாரர்கள் அரச சேவையில் வேலையில் இருக்கக் கூடாது.",
        "expected_rule_diff": "none (both: employed_in_public_service == false)",
        "explanation": "Both clauses forbid public-service employment at the time of application, with different word order.",
    },
    {
        "pair": "si-ta",
        "domain": "deadline",
        "label": "EQUIVALENT",
        "clause_a": "අයදුම්පත් 2026 දෙසැම්බර් 31 දිනට හෝ ඊට පෙර භාර දිය යුතුය.",
        "clause_b": "விண்ணப்பங்கள் 2026 டிசம்பர் 31 அல்லது அதற்கு முன்னர் சமர்ப்பிக்கப்பட வேண்டும்.",
        "expected_rule_diff": "none (both: application_date <= 2026-12-31)",
        "explanation": "Both clauses state the same inclusive deadline of 31 December 2026.",
    },
    {
        "pair": "si-ta",
        "domain": "scholarship",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 ට අඩු විය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் 24 வயது அல்லது அதற்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: age < 24; B: age <= 24 (witness age = 24 is eligible only under B)",
        "explanation": "The Sinhala clause excludes age 24 (strict <), but the Tamil clause says \"24 or younger\" (inclusive <=).",
    },
    {
        "pair": "si-ta",
        "domain": "financial_aid",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 ට අඩු විය යුතුය.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 500,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: annual_family_income < 500000; B: annual_family_income <= 500000 (witness income = 500000)",
        "explanation": "The Sinhala clause is strict, while the Tamil \"not exceeding\" clause includes LKR 500,000 itself.",
    },
    {
        "pair": "si-ta",
        "domain": "recruitment",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "අයදුම්කරුවන්ගේ වයස අවුරුදු 18 හෝ ඊට වැඩි විය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் 18 வயதுக்கு மேற்பட்டவராக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: age >= 18; B: age > 18 (witness age = 18 is eligible only under A)",
        "explanation": "The Sinhala clause includes age 18, but the Tamil clause \"older than 18\" excludes it.",
    },
    {
        "pair": "si-ta",
        "domain": "university_admission",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "අයදුම්කරුවන්ගේ GPA 2.5 හෝ ඊට වැඩි විය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்களின் GPA 2.5-க்கு மேலாக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: gpa >= 2.5; B: gpa > 2.5 (witness gpa = 2.5 is eligible only under A)",
        "explanation": "The inclusive minimum in Sinhala becomes a strict lower bound in Tamil. A GPA of exactly 2.5 is accepted only under the Sinhala clause.",
    },
    {
        "pair": "si-ta",
        "domain": "deadline",
        "label": "BOUNDARY_MISMATCH",
        "clause_a": "අයදුම්පත් 2026 දෙසැම්බර් 31 දිනට හෝ ඊට පෙර භාර දිය යුතුය.",
        "clause_b": "விண்ணப்பங்கள் 2026 டிசம்பர் 31-க்கு முன்னர் சமர்ப்பிக்கப்பட வேண்டும்.",
        "expected_rule_diff": "A: application_date <= 2026-12-31; B: application_date < 2026-12-31 (witness date = 2026-12-31)",
        "explanation": "The Tamil clause says \"before 31 December\", so applications submitted on 31 December itself are rejected. The Sinhala clause accepts them.",
    },
    {
        "pair": "si-ta",
        "domain": "financial_aid",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "දෙමාපියන්ගේ වාර්ෂික ආදායම රු. 500,000 නොඉක්මවිය යුතුය.",
        "clause_b": "பெற்றோரின் ஆண்டு வருமானம் ரூ. 600,000-க்கு மிகாமல் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: annual_family_income <= 500000; B: annual_family_income <= 600000",
        "explanation": "The income ceiling is different (LKR 500,000 vs LKR 600,000).",
    },
    {
        "pair": "si-ta",
        "domain": "scholarship",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "තෝරාගත් ශිෂ්‍යයන්ට මාසිකව රු. 10,000 ක් ලැබේ.",
        "clause_b": "தேர்ந்தெடுக்கப்பட்ட மாணவர்களுக்கு மாதம் ரூ. 12,000 வழங்கப்படும்.",
        "expected_rule_diff": "A: monthly_stipend == 10000; B: monthly_stipend == 12000",
        "explanation": "The monthly stipend amount differs between the versions (LKR 10,000 vs LKR 12,000).",
    },
    {
        "pair": "si-ta",
        "domain": "deadline",
        "label": "THRESHOLD_MISMATCH",
        "clause_a": "අයදුම්පත් 2026 නොවැම්බර් 30 දිනට හෝ ඊට පෙර භාර දිය යුතුය.",
        "clause_b": "விண்ணப்பங்கள் 2026 டிசம்பர் 15 அல்லது அதற்கு முன்னர் சமர்ப்பிக்கப்பட வேண்டும்.",
        "expected_rule_diff": "A: application_date <= 2026-11-30; B: application_date <= 2026-12-15",
        "explanation": "The closing dates do not match (30 November 2026 vs 15 December 2026).",
    },
    {
        "pair": "si-ta",
        "domain": "scholarship",
        "label": "NEGATION_CONFLICT",
        "clause_a": "අයදුම්කරුවන් මීට පෙර මහපොළ ශිෂ්‍යත්වය ලබා නොතිබිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் இதற்கு முன்பு மஹபொல புலமைப்பரிசிலைப் பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "A: previous_mahapola == false; B: previous_mahapola == true (polarity flipped)",
        "explanation": "The Sinhala clause disqualifies previous recipients, while the Tamil clause requires previous receipt.",
    },
    {
        "pair": "si-ta",
        "domain": "recruitment",
        "label": "NEGATION_CONFLICT",
        "clause_a": "අයදුම්කරුවන් රැකියාවක නිරත නොවිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் வேலையில் இருக்க வேண்டும்.",
        "expected_rule_diff": "A: currently_employed == false; B: currently_employed == true (polarity flipped)",
        "explanation": "The Tamil clause requires employment, which is the opposite of the Sinhala condition.",
    },
    {
        "pair": "si-ta",
        "domain": "financial_aid",
        "label": "NEGATION_CONFLICT",
        "clause_a": "අයදුම්කරුවන් වෙනත් ශිෂ්‍යත්වයක් ලබන්නන් නොවිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் வேறொரு புலமைப்பரிசிலைப் பெற்றிருப்பவராக இருக்க வேண்டும்.",
        "expected_rule_diff": "A: holds_other_scholarship == false; B: holds_other_scholarship == true (polarity flipped)",
        "explanation": "The Sinhala clause bars holders of another scholarship; the Tamil clause requires them.",
    },
    {
        "pair": "si-ta",
        "domain": "fees",
        "label": "NEGATION_CONFLICT",
        "clause_a": "අයදුම්පත් ගාස්තුව ආපසු නොගෙවේ.",
        "clause_b": "விண்ணப்பக் கட்டணம் திருப்பிச் செலுத்தப்படும்.",
        "expected_rule_diff": "A: application_fee_refundable == false; B: application_fee_refundable == true (polarity flipped)",
        "explanation": "The Sinhala clause says the fee is not refunded; the Tamil clause says the fee is refunded.",
    },
    {
        "pair": "si-ta",
        "domain": "scholarship",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "අයදුම්කරුවන්ගේ වයස අවුරුදු 24 ට අඩු විය යුතු අතර මීට පෙර මහපොළ ශිෂ්‍යත්වය ලබා නොතිබිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் 24 வயதுக்குக் குறைவாக இருக்க வேண்டும்.",
        "expected_rule_diff": "B omits previous_mahapola == false",
        "explanation": "The Tamil clause keeps the age rule but drops the condition that the applicant must not have received the Mahapola Scholarship before.",
    },
    {
        "pair": "si-ta",
        "domain": "university_admission",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "අයදුම්කරුවන් උසස් පෙළ විභාගය සමත් වී තිබිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் உயர்தரப் பரீட்சையில் தேர்ச்சி பெற்றிருக்க வேண்டும் மற்றும் கணிதத்தில் தேர்ச்சி பெற்றிருக்க வேண்டும்.",
        "expected_rule_diff": "B adds mathematics_pass == true",
        "explanation": "The Tamil clause adds an extra requirement: the applicant must also have passed Mathematics.",
    },
    {
        "pair": "si-ta",
        "domain": "recruitment",
        "label": "MISSING_OR_EXTRA_CONDITION",
        "clause_a": "අයදුම්කරුවන් ශ්‍රී ලංකා පුරවැසියන් විය යුතු අතර අවුරුදු 45 ට වැඩි නොවිය යුතුය.",
        "clause_b": "விண்ணப்பதாரர்கள் இலங்கைக் குடிமக்களாக இருக்க வேண்டும்.",
        "expected_rule_diff": "B omits age <= 45",
        "explanation": "The Tamil clause keeps the citizenship condition but drops the maximum age of 45.",
    },
]


def build_records() -> list[dict[str, Any]]:
    """Turn the curated entries into dataset records with stable ids."""
    label_counters: Counter[str] = Counter()
    records: list[dict[str, Any]] = []
    for entry in ENTRIES:
        label = entry["label"]
        label_counters[label] += 1
        slug = label.lower().replace("_", "-")
        lang_a, lang_b = LANGUAGE_PAIRS[entry["pair"]]
        records.append(
            {
                "id": f"{slug}-{label_counters[label]:02d}",
                "domain": entry["domain"],
                "lang_a": lang_a,
                "lang_b": lang_b,
                "clause_a": entry["clause_a"],
                "clause_b": entry["clause_b"],
                "label": label,
                "severity": SEVERITY_BY_LABEL[label],
                "expected_rule_diff": entry["expected_rule_diff"],
                "explanation": entry["explanation"],
                "is_synthetic": True,
            }
        )
    return records


def validate(records: list[dict[str, Any]]) -> None:
    """Check record counts, balance and text integrity before writing."""
    errors: list[str] = []

    if len(records) != 60:
        errors.append(f"expected 60 records, found {len(records)}")

    label_counts = Counter(record["label"] for record in records)
    for label, expected in EXPECTED_LABEL_COUNTS.items():
        if label_counts.get(label, 0) != expected:
            errors.append(
                f"label {label}: expected {expected}, found {label_counts.get(label, 0)}"
            )
    unexpected_labels = sorted(set(label_counts) - set(LABELS))
    if unexpected_labels:
        errors.append(f"unknown labels: {unexpected_labels}")

    pair_counts: Counter[str] = Counter()
    for record in records:
        pair = f"{record['lang_a']}-{record['lang_b']}"
        pair_counts[pair] += 1
        if LANGUAGE_PAIRS.get(pair) is None:
            errors.append(f"record {record['id']}: invalid language pair {pair}")
        for field in FIELDS:
            value = record.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                errors.append(f"record {record['id']}: empty field {field}")
        if record["is_synthetic"] is not True:
            errors.append(f"record {record['id']}: is_synthetic must be True")
        if record["label"] == "EQUIVALENT" and record["severity"] != "none":
            errors.append(f"record {record['id']}: EQUIVALENT must have severity none")
        if record["label"] != "EQUIVALENT" and record["severity"] == "none":
            errors.append(f"record {record['id']}: mismatch must have a severity")
    for pair, expected in EXPECTED_PAIR_COUNTS.items():
        if pair_counts.get(pair, 0) != expected:
            errors.append(f"pair {pair}: expected {expected}, found {pair_counts.get(pair, 0)}")

    ids = [record["id"] for record in records]
    if len(set(ids)) != len(ids):
        errors.append("duplicate record ids")

    if errors:
        raise ValueError("Dataset validation failed:\n- " + "\n- ".join(errors))


def write_outputs(records: list[dict[str, Any]]) -> None:
    """Write the JSONL and CSV files as UTF-8 without BOM."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with JSONL_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    with CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(FIELDS))
        writer.writeheader()
        for record in records:
            row = dict(record)
            row["is_synthetic"] = "true" if record["is_synthetic"] else "false"
            writer.writerow(row)


def main() -> int:
    records = build_records()
    validate(records)
    write_outputs(records)

    label_counts = Counter(record["label"] for record in records)
    pair_counts = Counter(f"{record['lang_a']}-{record['lang_b']}" for record in records)
    domain_counts = Counter(record["domain"] for record in records)

    print(f"total records: {len(records)}")
    print(
        "by label: "
        + ", ".join(f"{label}={label_counts[label]}" for label in LABELS)
    )
    print(
        "by language pair: "
        + ", ".join(f"{pair}={pair_counts[pair]}" for pair in LANGUAGE_PAIRS)
    )
    print(
        "by domain: "
        + ", ".join(f"{domain}={domain_counts[domain]}" for domain in sorted(domain_counts))
    )
    print(f"wrote {JSONL_PATH.relative_to(PROJECT_ROOT).as_posix()} ({len(records)} lines)")
    print(
        f"wrote {CSV_PATH.relative_to(PROJECT_ROOT).as_posix()} "
        f"({len(records)} data rows + header)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
