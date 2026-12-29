"""Fixed content: sites, readiness checks, hazards and policies. All sites are invented."""

SITES = [  # id, name, nation, note
    ("s01", "Northmoor", "England", "Teaching hospital. Managed Wi-Fi and its own device team."),
    ("s02", "Tyne Vale", "England", "Community clinic in a shared building."),
    ("s03", "Saltmarsh", "England", "Outpatient clinic. Guest Wi-Fi only in two rooms."),
    ("s04", "Hartwell", "England", "Memory clinic in a mental health trust."),
    ("s05", "Copperhill", "England", "Runs clinics on two days a week."),
    ("s06", "Glen Orrin", "Scotland", "Rural clinic with a slow link."),
    ("s07", "Kirkbrae", "Scotland", "City clinic. Change freeze in the last week of each month."),
    ("s08", "Cwm Derw", "Wales", "Bilingual clinic. User guides needed in Welsh and English."),
    ("s09", "Afon Las", "Wales", "Shares IT support with a neighbouring site."),
    ("s10", "Lough Bawn", "Northern Ireland", "Separate information governance process."),
]

# id, group, title, owner, what counts as evidence, automatic?
CHECKS = [
    (
        "network",
        "IT",
        "Outbound route to the hub tested from the clinic room",
        "Site IT",
        "Test date, room and firewall change number",
        False,
    ),
    ("support", "IT", "Support contacts and hours agreed", "Site IT", "Names or team mailbox, hours, escalation route", False),
    (
        "devices",
        "IT",
        "At least two devices enrolled and every device compliant",
        "Hub technology",
        "Worked out from the device register",
        True,
    ),
    ("dspt", "Information governance", "Organisation's DSPT status confirmed", "Site IG", "Status and publication date", False),
    ("dpia", "Information governance", "DPIA and data flow map approved locally", "Site IG", "Approval reference", False),
    (
        "transfer",
        "Information governance",
        "Test transfer received and verified",
        "Hub technology",
        "Worked out from the transfer log",
        True,
    ),
    ("dtac", "Clinical safety", "DTAC evidence shared with the site", "Hub technology", "Version sent and to whom", False),
    (
        "dcb0129",
        "Clinical safety",
        "Safety case covers the release being installed (DCB0129)",
        "Hub clinical safety officer",
        "Safety case version",
        False,
    ),
    (
        "dcb0160",
        "Clinical safety",
        "Local hazard log reviewed for this release (DCB0160)",
        "Site clinical safety officer",
        "Review date and name",
        False,
    ),
    (
        "install",
        "Technical test",
        "Release installs and passes its checks here",
        "Hub technology",
        "Worked out from the install test",
        True,
    ),
    ("rollback", "Technical test", "Return to the previous state rehearsed", "Hub technology", "Date and time taken", False),
    ("training", "People", "Clinic staff trained and user guide handed over", "Clinic lead", "Number trained and date", False),
    ("downtime", "People", "Paper downtime procedure walked through", "Clinic lead", "Date and who took part", False),
]
PER_RELEASE = ("dcb0129", "dcb0160", "install")  # reopened whenever a different release is planned

HAZARDS = [  # id, hazard, possible harm, severity, likelihood before, control, likelihood after, live evidence key
    (
        "H1",
        "A clinic runs a release that is not the approved one",
        "Clinician sees a score from an unassessed model",
        4,
        3,
        "Signed packages, checksum at install, one approved release per site",
        1,
        "releases",
    ),
    (
        "H2",
        "Scores are wrong although the package is intact",
        "A person who needs follow-up is not referred",
        4,
        3,
        "Pilot at one site, score monitoring, automatic hold, rollback",
        2,
        "monitoring",
    ),
    (
        "H3",
        "A tablet update changes what the sensor reports",
        "Scores drift without anyone noticing",
        4,
        3,
        "Input monitoring per site, device versions in the register",
        2,
        "monitoring",
    ),
    (
        "H4",
        "Identifiable data leaves the clinic",
        "Breach of confidentiality",
        3,
        3,
        "Identifier scan blocks the file, pseudonymised IDs, encryption",
        1,
        "transfers",
    ),
    (
        "H5",
        "The tool is unavailable during a clinic",
        "Delay, or a decision taken without the assessment",
        3,
        4,
        "Paper downtime procedure, assessments held on the device and sent later",
        2,
        "incidents",
    ),
    (
        "H6",
        "A clinician relies on the score alone",
        "Wrong decision for the person",
        4,
        3,
        "Training, wording on screen, score shown as support for clinical judgement",
        2,
        "training",
    ),
]

POLICY = {
    "min_os": {"Windows": "10.0.22631", "macOS": "14.0", "iPadOS": "17.0", "iOS": "17.0", "Android": "14", "Linux": "5.15"},
    "max_days_silent": 7,
}
IMPACT = {"clinic stopped": 1, "clinic slowed": 2, "one person or device": 3}
URGENCY = {"clinic running now": 1, "before the next clinic": 2, "can be planned": 3}
TARGET_HOURS = {"P1": 4, "P2": 8, "P3": 24, "P4": 72}
