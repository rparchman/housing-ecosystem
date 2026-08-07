"""
All 83 Michigan counties, alphabetical. Backend counterpart to
apps/web/src/lib/michiganCounties.ts — kept as a duplicated static list
(counties don't change) rather than a shared package, matching how the
frontend already duplicates this same static reference data rather than
fetching it from the DB. Used to validate county-rights grants
(PUT /auth/users/{id}/counties) so an admin can't accidentally grant
access to a typo'd, non-existent county name.
"""

MICHIGAN_COUNTIES = (
    "Alcona", "Alger", "Allegan", "Alpena", "Antrim", "Arenac", "Baraga", "Barry",
    "Bay", "Benzie", "Berrien", "Branch", "Calhoun", "Cass", "Charlevoix",
    "Cheboygan", "Chippewa", "Clare", "Clinton", "Crawford", "Delta", "Dickinson",
    "Eaton", "Emmet", "Genesee", "Gladwin", "Gogebic", "Grand Traverse", "Gratiot",
    "Hillsdale", "Houghton", "Huron", "Ingham", "Ionia", "Iosco", "Iron",
    "Isabella", "Jackson", "Kalamazoo", "Kalkaska", "Kent", "Keweenaw", "Lake",
    "Lapeer", "Leelanau", "Lenawee", "Livingston", "Luce", "Mackinac", "Macomb",
    "Manistee", "Marquette", "Mason", "Mecosta", "Menominee", "Midland",
    "Missaukee", "Monroe", "Montcalm", "Montmorency", "Muskegon", "Newaygo",
    "Oakland", "Oceana", "Ogemaw", "Ontonagon", "Osceola", "Oscoda", "Otsego",
    "Ottawa", "Presque Isle", "Roscommon", "Saginaw", "St. Clair", "St. Joseph",
    "Sanilac", "Schoolcraft", "Shiawassee", "Tuscola", "Van Buren", "Washtenaw",
    "Wayne", "Wexford",
)
