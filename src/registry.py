"""Learner's workspace for the ClinicalTrials.gov API exercises."""

# from urllib.request import urlopen
import urllib.request
import json
import re

from urllib.parse import urlencode
from typing import Any
from pathlib import Path

from drug import is_placebo_intervention


def fetch_one_page(
    condition: str, page_size: int = 3, page_token: str | None = None
) -> dict[str, Any]:
    """Fetch one page of matching studies"""
    if not condition.strip():
        raise ValueError("condition must not be empty")

    parameters = {
        "query.cond": condition,
        "pageSize": page_size,
        "countTotal": "true",
    }

    if page_token is not None:
        parameters["pageToken"] = page_token

    query_string = urlencode(parameters)
    url_path = f"https://clinicaltrials.gov/api/v2/studies?{query_string}"

    with urllib.request.urlopen(url_path) as response:
        data = json.load(response)
        return data


def fetch_all_studies(
    condition: str,
    page_size: int = 100,
    max_studies: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch all pages of matching studies"""
    all_studies = []
    page_token = None
    page_number = 0
    while True:
        page_number += 1
        print(f"Fetching page {page_number}")
        page = fetch_one_page(condition, page_size=page_size, page_token=page_token)
        all_studies.extend(page["studies"])
        if max_studies is not None and len(all_studies) >= max_studies:
            return all_studies[:max_studies]
        next_page_token = page.get("nextPageToken")
        page_token = next_page_token
        if not next_page_token:
            break

    return all_studies


def flatten_study(study: dict[str, Any]) -> dict[str, Any]:
    """Flatten a study dictionary and select only the fields we are interested in."""
    protocol = study.get("protocolSection", {})
    identification = protocol.get("identificationModule", {})
    status = protocol.get("statusModule", {})
    design = protocol.get("designModule", {})
    eligibility = protocol.get("eligibilityModule", {})
    interventions_module = protocol.get("armsInterventionsModule", {})
    raw_interventions = interventions_module.get("interventions", [])

    interventions = []

    for intervention in raw_interventions:
        interventions.append(
            {
                "type": intervention.get("type"),
                "name": intervention.get("name"),
                "other_names": intervention.get("otherNames", []),
            }
        )

    references_module = protocol.get("referencesModule", {})
    raw_references = references_module.get("references", [])

    references = []

    for reference in raw_references:
        pmid = reference.get("pmid")
        if not pmid:
            continue
        references.append({"pmid": pmid, "type": reference.get("type")})

    row = {
        "nct_id": identification.get("nctId"),
        "organization": identification.get("organization", {}).get("fullName"),
        "brief_title": identification.get("briefTitle"),
        "official_title": identification.get("officialTitle"),
        "overall_status": status.get("overallStatus"),
        "why_stopped": status.get("whyStopped"),
        "has_expanded_access": status.get("expandedAccessInfo", {}).get(
            "hasExpandedAccess"
        ),
        "start_date": status.get("startDateStruct", {}).get("date"),
        "start_date_type": status.get("startDateStruct", {}).get("type"),
        "primary_completion_date": status.get("primaryCompletionDateStruct", {}).get(
            "date"
        ),
        "primary_completion_date_type": status.get(
            "primaryCompletionDateStruct", {}
        ).get("type"),
        "completion_date": status.get("completionDateStruct", {}).get("date"),
        "completion_date_type": status.get("completionDateStruct", {}).get("type"),
        "brief_summary": protocol.get("descriptionModule", {}).get("briefSummary"),
        "conditions": protocol.get("conditionsModule", {}).get("conditions", []),
        "study_type": design.get("studyType"),
        "phases": design.get("phases", []),
        "time_perspective": design.get("designInfo", {}).get("timePerspective"),
        "enrollment_count": design.get("enrollmentInfo", {}).get("count"),
        "enrollment_type": design.get("enrollmentInfo", {}).get("type"),
        "interventions": interventions,
        "eligibility_criteria": eligibility.get("eligibilityCriteria"),
        "healthy_volunteers": eligibility.get("healthyVolunteers"),
        "sex": eligibility.get("sex"),
        "standard_ages": eligibility.get("stdAges", []),
        "study_population": eligibility.get("studyPopulation"),
        "sampling_method": eligibility.get("samplingMethod"),
        "locations": protocol.get("contactsLocationsModule", {}).get("locations", []),
        "has_results": study.get("hasResults", False),
        "references": references,  # PubMed IDs + type (BACKGROUND / RESULT / DERIVED)
        "acronym": identification.get("acronym"),
        "primary_endpoint": "; ".join(
            o.get("measure", "")
            for o in protocol.get("outcomesModule", {}).get("primaryOutcomes", [])
        )
        or None,
        "results": format_results(study),  # posted primary outcome results, or None
    }

    return row


RESULTS_MAX_CHARS = 4000  # keeps the prompt small; long per-visit tables are cut


def format_results(study: dict[str, Any]) -> str | None:
    """Results posted on ClinicalTrials.gov for the PRIMARY outcomes, as compact text.

    Per outcome: title, time frame, the value per group (e.g. drug vs placebo) and,
    if the sponsor posted one, the statistical test with its p-value. None if no results.
    """
    measures = (
        study.get("resultsSection", {})
        .get("outcomeMeasuresModule", {})
        .get("outcomeMeasures", [])
    )
    primary = [m for m in measures if m.get("type") == "PRIMARY"]
    if not primary:
        return None

    lines = ["Results posted on ClinicalTrials.gov by the sponsor (primary outcomes):"]
    for i, m in enumerate(primary, 1):
        groups = {g["id"]: g.get("title", g["id"]) for g in m.get("groups", [])}
        n_by_group = {
            c["groupId"]: c.get("value")
            for d in m.get("denoms", [])[:1]  # first denominator = participants
            for c in d.get("counts", [])
        }
        stat = ", ".join(x for x in (m.get("paramType"), m.get("dispersionType")) if x)
        unit = m.get("unitOfMeasure", "")
        lines.append(
            f"Primary outcome {i}: {m.get('title', '?')} ({m.get('timeFrame', 'time frame not given')})."
            f" Measure: {stat.lower().replace('_', ' ')}{', ' + unit if unit else ''}."
        )
        for cls in m.get("classes", []):
            for cat in cls.get("categories", []):
                label = " / ".join(x for x in (cls.get("title"), cat.get("title")) if x)
                for v in cat.get("measurements", []):
                    spread = v.get("spread") or (
                        f"{v['lowerLimit']} to {v['upperLimit']}"
                        if v.get("lowerLimit") and v.get("upperLimit")
                        else None
                    )
                    n = n_by_group.get(v.get("groupId"))
                    lines.append(
                        f"  - {groups.get(v.get('groupId'), v.get('groupId'))}"
                        f"{f' (n={n})' if n else ''}{f' [{label}]' if label else ''}: "
                        f"{v.get('value', 'NA')}{f' ({spread})' if spread else ''}"
                    )
        for a in m.get("analyses", []):
            compared = " vs ".join(groups.get(g, g) for g in a.get("groupIds", []))
            parts = [a.get("statisticalMethod"), f"p={a['pValue']}" if a.get("pValue") else None]
            if a.get("paramType") and a.get("paramValue"):
                ci = (
                    f" (CI {a['ciLowerLimit']} to {a['ciUpperLimit']})"
                    if a.get("ciLowerLimit") and a.get("ciUpperLimit")
                    else ""
                )
                parts.append(f"{a['paramType']} {a['paramValue']}{ci}")
            parts = [p for p in parts if p]
            if parts:
                lines.append(f"  Analysis ({compared}): {'; '.join(parts)}")

    text = "\n".join(lines)
    if len(text) > RESULTS_MAX_CHARS:
        text = text[:RESULTS_MAX_CHARS] + "\n  [cut: more rows on ClinicalTrials.gov]"
    return text


def names_disease(row, disease: str, term: str | None = None, exclude: list[str] = ()) -> bool:
    """True if one of the trial's listed conditions names the disease.

    The registry search also returns related diseases (e.g. 'spinal muscular atrophy'
    finds prostate cancer and post-polio trials). A condition names the disease if it
    has every word of the disease name, in any order ('Muscular Atrophy, Spinal'), or
    the short term as a whole word ('SMA', not 'SMARD1'). Conditions containing an
    `exclude` word are ignored, e.g. 'bulbar' for Kennedy's disease (spinal and bulbar
    muscular atrophy)."""
    words = set(re.findall(r"[a-z0-9]+", disease.lower()))
    term_re = re.compile(rf"\b{re.escape(term.lower())}\b") if term else None
    for condition in row.get("conditions", []):
        text = condition.lower()
        if any(x.lower() in text for x in exclude):
            continue
        if words <= set(re.findall(r"[a-z0-9]+", text)) or (term_re and term_re.search(text)):
            return True
    return False


DRUG_TYPES = {"DRUG", "BIOLOGICAL", "GENETIC", "COMBINATION_PRODUCT"}


def is_drug_trial(row) -> bool:
    """Interventional trial with at least one drug-like intervention that is not a placebo."""
    return row.get("study_type") == "INTERVENTIONAL" and any(
        i.get("type") in DRUG_TYPES and not is_placebo_intervention(i)
        for i in row.get("interventions", [])
    )


if __name__ == "__main__":
    condition = "amyotrophic lateral sclerosis"
    project_root = Path(__file__).resolve().parent.parent

    all_studies = fetch_all_studies(condition)
    rows = [flatten_study(study) for study in all_studies]
    drug_rows = [row for row in rows if is_drug_trial(row)]
    print(f"All trials: {len(rows)}")
    print(f"Drug trials: {len(drug_rows)}")

    output_data_dir = project_root / "data" / "processed"
    output_data_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(
        output_data_dir / f"{'_'.join(condition.lower().split())}_drug_trials.json"
    )
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(drug_rows, file, indent=2, ensure_ascii=False)

    print(f"Saved {len(drug_rows)} drug trials to {output_path}")

    # Grouping trails by drug and phase number, adding also overall status
    # drug_rows
