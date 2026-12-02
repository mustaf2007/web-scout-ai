from webscout.opportunities import extract_single_page_opportunity


def _page(title, body, segments, url="https://example.org/job/detail"):
    return {
        "source_url": url,
        "title": title + " - QaranJobs.com - Somali Jobs",
        "text": body,
        "narrative_segments": [
            {"text": text, "source_section": section}
            for section, text in segments
        ],
        "completeness_status": "partial",
        "warnings": ["content-protection marker; substantive content requires review"],
        "quality_status": "needs_review",
    }


def test_extracts_single_mercy_corps_opportunity_and_keeps_date_fields_separate():
    page = _page(
        "Localized Content Creation Officer for Micro Mentor Somali platform – Jijiga, Somali Regional State of Ethiopia",
        """Posted on April 8, 2021
Mercy Corps Ethiopia
Project/Consultancy Title : Localized Content Creation Officer for Micro Mentor Somali platform
Project Location(s) : Ethiopia
Job Description
The role supports localization of the MicroMentor Somali platform and its content.
Deadline: April 17, 2021
Job Requirements
Strong writing and communication skills.""",
        [
            ("Localized Content Creation Officer", "Posted on April 8, 2021"),
            ("Mercy Corps Ethiopia", "Mercy Corps Ethiopia"),
            ("Mercy Corps Ethiopia", "Project/Consultancy Title : Localized Content Creation Officer for Micro Mentor Somali platform"),
            ("Mercy Corps Ethiopia", "Project Location(s) : Ethiopia"),
            ("Mercy Corps Ethiopia", "Job Description"),
            ("Mercy Corps Ethiopia", "The role supports localization of the MicroMentor Somali platform and its content."),
            ("Mercy Corps Ethiopia", "Deadline: April 17, 2021"),
            ("Mercy Corps Ethiopia", "Job Requirements"),
            ("Mercy Corps Ethiopia", "Strong writing and communication skills."),
        ],
    )
    row = extract_single_page_opportunity(page)
    assert row is not None
    assert row["job_title"].startswith("Localized Content Creation Officer")
    assert row["employer"] == "Mercy Corps Ethiopia"
    assert row["publication_date"] == "2021-04-08"
    assert row["application_deadline"] == "2021-04-17"
    assert row["location"] == "Ethiopia"
    assert row["opportunity_type"] == "employment"
    assert row["classification"] == "employment"
    assert row["extraction_status"] == "partial"
    assert row["quality_status"] == "needs_review"
    assert row["extraction_warnings"]
    assert row["field_evidence"]["publication_date"]


def test_extracts_irc_finance_assistant_as_one_record():
    page = _page(
        "Finance Assistant-Re Advertisement – Dollo -Melkadida, Somali Regional State of Ethiopia",
        """Posted on April 8, 2021
IRC
Finance Assistant-Re Advertisement
Deadline Apr 16, 2021
Category: Accounting and Finance
Location: Dollo -Melkadida, Somali Regional State of Ethiopia
Employment Type: Contract
Job Description
Support the finance manager with cash controls, records and monthly reports.
Job Requirements
BA degree in accounting with zero years related work experience.""",
        [
            ("Finance Assistant-Re Advertisement", "Posted on April 8, 2021"),
            ("Finance Assistant-Re Advertisement", "IRC"),
            ("Finance Assistant-Re Advertisement", "Deadline Apr 16, 2021"),
            ("Finance Assistant-Re Advertisement", "Category: Accounting and Finance"),
            ("Finance Assistant-Re Advertisement", "Location: Dollo -Melkadida, Somali Regional State of Ethiopia"),
            ("Finance Assistant-Re Advertisement", "Employment Type: Contract"),
            ("Finance Assistant-Re Advertisement", "Job Description"),
            ("Finance Assistant-Re Advertisement", "Support the finance manager with cash controls, records and monthly reports."),
            ("Finance Assistant-Re Advertisement", "Job Requirements"),
            ("Finance Assistant-Re Advertisement", "BA degree in accounting with zero years related work experience."),
        ],
    )
    row = extract_single_page_opportunity(page)
    assert row is not None
    assert row["job_title"] == "Finance Assistant-Re Advertisement"
    assert row["employer"] == "IRC"
    assert row["publication_date"] == "2021-04-08"
    assert row["application_deadline"] == "2021-04-16"
    assert row["employment_type"] == "Contract"
    assert row["category"] == "Accounting and Finance"
    assert row["location"].startswith("Dollo")
    assert row["opportunity_type"] == "employment"
    assert "BA degree" in row["qualifications"]


def test_extracts_sidra_tor_as_consultancy_not_staff_vacancy():
    page = _page(
        "TERMS OF REFERENCE (TOR) FOR DEVELOPING PUNTLAND SCHOOL CODE OF CONDUCT – Somalia",
        """Posted on April 11, 2021
SIDRA Institute
TERMS OF REFERENCE (TOR) FOR DEVELOPING PUNTLAND SCHOOL CODE OF CONDUCT
This consultancy work for developing Puntland School Code of Conduct has the following key objectives.
The assignment will take 30 working days in Garowe.
SIDRA invites interested individual consultants/firm to submit proposals latest on 22 nd April 2021 before 12:00 Noon.""",
        [
            ("TERMS OF REFERENCE", "Posted on April 11, 2021"),
            ("SIDRA Institute", "SIDRA Institute"),
            ("TERMS OF REFERENCE", "Background"),
            ("TERMS OF REFERENCE", "This consultancy work for developing Puntland School Code of Conduct has the following key objectives."),
            ("TERMS OF REFERENCE", "The assignment will take 30 working days in Garowe."),
            ("TERMS OF REFERENCE", "SIDRA invites interested individual consultants/firm to submit proposals latest on 22 nd April 2021 before 12:00 Noon."),
        ],
    )
    row = extract_single_page_opportunity(page)
    assert row is not None
    assert row["employer"] == "SIDRA Institute"
    assert row["publication_date"] == "2021-04-11"
    assert row["application_deadline"] == "2021-04-22"
    assert row["opportunity_type"] == "consultancy"
    assert row["classification"] == "consultancy"
    assert "consultancy" in " ".join(row["classification_evidence"]).lower()


def test_does_not_promote_generic_homepage_or_invent_missing_dates():
    homepage = {
        "source_url": "https://example.org/",
        "title": "Example Jobs",
        "text": "Browse jobs and opportunities. Find more information and read our latest news.",
        "narrative_segments": [],
    }
    assert extract_single_page_opportunity(homepage) is None


def test_missing_application_deadline_remains_blank():
    page = _page(
        "Project Officer – Garowe, Somalia",
        """Posted on May 2, 2024
        Organization: Example Development Institute
        Location: Garowe, Somalia
        Job Description
        Support programme implementation and partner coordination in the field.""",
        [
            ("Project Officer", "Posted on May 2, 2024"),
            ("Example Development Institute", "Organization: Example Development Institute"),
            ("Project Officer", "Location: Garowe, Somalia"),
            ("Project Officer", "Job Description"),
            ("Project Officer", "Support programme implementation and partner coordination in the field."),
        ],
    )
    row = extract_single_page_opportunity(page)
    assert row is not None
    assert row["publication_date"] == "2024-05-02"
    assert "application_deadline" not in row


def test_does_not_turn_a_vacancy_listing_page_into_one_opportunity():
    listing = {
        "source_url": "https://example.org/jobs",
        "title": "Current Vacancies",
        "text": (
            "Posted on April 8, 2021. Deadline April 17, 2021. "
            "Finance Assistant. Posted on April 9, 2021. Deadline April 18, 2021. "
            "Browse more opportunities and apply through the portal. "
            "This page lists several opportunities and links to their detail pages."
        ),
        "narrative_segments": [],
    }
    assert extract_single_page_opportunity(listing) is None
