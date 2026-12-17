"""A small fictional CRM: accounts, contacts and opportunities of an energy-services vendor.

Every company, person and domain here is invented. The names include deliberate traps:
look-alike companies, a parent and its subsidiary, a contact who changed employer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

STAGES = ["Discovery", "Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]
OPEN_STAGES = STAGES[:4]
PRODUCTS = ["Energy Monitoring", "Solar PPA", "EV Charging", "Demand Response", "Energy Audit"]

# id, name, domain, industry, city
ACCOUNTS = [
    ("A01", "Northwind Foods", "northwindfoods.com", "Food distribution", "Calgary"),
    ("A02", "Northwind Freight", "northwindfreight.ca", "Logistics", "Edmonton"),
    ("A03", "Harbor Point Hotels", "harborpointhotels.com", "Hospitality", "Vancouver"),
    ("A04", "Harbor Point Marina", "hpmarina.ca", "Recreation", "Victoria"),
    ("A05", "Granite Ridge Construction", "graniteridge.build", "Construction", "Kelowna"),
    ("A06", "Maple Crest Clinics", "maplecrestclinics.ca", "Healthcare", "Surrey"),
    ("A07", "Silverline Cold Storage", "silverlinecold.com", "Cold storage", "Delta"),
    ("A08", "Bluewater Aquatics Centre", "bluewateraquatics.org", "Recreation", "Burnaby"),
    ("A09", "Copperleaf Schools", "copperleafschools.ca", "Education", "Richmond"),
    ("A10", "Copperleaf Schools Foundation", "copperleaffoundation.org", "Non-profit", "Richmond"),
    ("A11", "Evergreen Plastics", "evergreenplastics.com", "Manufacturing", "Abbotsford"),
    ("A12", "Summit Ridge Properties", "summitridgeprop.com", "Property management", "Vancouver"),
    ("A13", "Pacific Rim Data Centers", "prdc.net", "Data centers", "Kamloops"),
    ("A14", "Kestrel Auto Group", "kestrelauto.ca", "Automotive dealers", "Langley"),
    ("A15", "Tidewater Brewing Co.", "tidewaterbrewing.com", "Beverages", "Nanaimo"),
    ("A16", "Oakbridge Senior Living", "oakbridgeliving.ca", "Senior care", "Coquitlam"),
    ("A17", "Lumen Retail Group", "lumenretail.com", "Retail", "Vancouver"),
    ("A18", "Fraser Valley Greenhouses", "fvgreenhouses.ca", "Agriculture", "Chilliwack"),
    ("A19", "Ironwood Steel Fabrication", "ironwoodsteel.com", "Manufacturing", "Prince George"),
    ("A20", "Westshore Logistics", "westshorelog.com", "Logistics", "Port Coquitlam"),
]

# id, account, name, email, title
CONTACTS = [
    ("C01", "A01", "Dana Whitfield", "dana.whitfield@northwindfoods.com", "Facilities Director"),
    ("C02", "A01", "Raj Malhotra", "raj.malhotra@northwindfoods.com", "CFO"),
    ("C03", "A02", "Ellen Brooks", "ellen.brooks@northwindfreight.ca", "Fleet Manager"),
    ("C04", "A03", "Marco Bellini", "marco.bellini@harborpointhotels.com", "Chief Engineer"),
    ("C05", "A03", "Sophie Tran", "sophie.tran@harborpointhotels.com", "VP Operations"),
    ("C06", "A04", "Greg Olsen", "greg@hpmarina.ca", "General Manager"),
    ("C07", "A05", "Priya Nair", "priya.nair@graniteridge.build", "Sustainability Lead"),
    ("C08", "A06", "Tom Kaczmarek", "tom.k@maplecrestclinics.ca", "Operations Manager"),
    ("C09", "A07", "Alicia Moreno", "amoreno@silverlinecold.com", "Plant Manager"),
    ("C10", "A07", "Ben Carter", "bcarter@silverlinecold.com", "Controller"),
    ("C11", "A08", "Hannah Lee", "hannah.lee@bluewateraquatics.org", "Facility Supervisor"),
    ("C12", "A09", "Victor Osei", "vosei@copperleafschools.ca", "Director of Facilities"),
    ("C13", "A10", "Linda Park", "lpark@copperleaffoundation.org", "Executive Director"),
    ("C14", "A11", "Jorge Alvarez", "jorge.alvarez@evergreenplastics.com", "Plant Engineer"),
    ("C15", "A12", "Natalie Fox", "nfox@summitridgeprop.com", "Asset Manager"),
    ("C16", "A12", "Owen Price", "oprice@summitridgeprop.com", "Property Manager"),
    ("C17", "A13", "Kenji Watanabe", "kenji@prdc.net", "Head of Infrastructure"),
    ("C18", "A14", "Rachel Dubois", "rachel.dubois@kestrelauto.ca", "Group Operations Director"),
    ("C19", "A15", "Sam Holloway", "sam@tidewaterbrewing.com", "Co-founder"),
    ("C20", "A16", "Grace Mbeki", "gmbeki@oakbridgeliving.ca", "Facilities Manager"),
    ("C21", "A17", "Chris Novak", "chris.novak@lumenretail.com", "Energy Manager"),
    # Moved to Westshore Logistics; the CRM still has the old employer.
    ("C22", "A02", "Paul Henderson", "paul.henderson@northwindfreight.ca", "Operations Manager"),
    ("C23", "A18", "Mei Chen", "mei@fvgreenhouses.ca", "Owner"),
    ("C24", "A19", "Aaron Fitzgerald", "afitz@ironwoodsteel.com", "Maintenance Lead"),
    ("C25", "A20", "Laura Singh", "lsingh@westshorelog.com", "COO"),
]

# id, account, name, product, stage, amount (CAD), close date
OPPORTUNITIES = [
    ("O01", "A01", "Northwind Foods - Energy Monitoring", "Energy Monitoring", "Proposal", 48000, "2027-03-31"),
    ("O02", "A01", "Northwind Foods - Solar PPA Calgary DC", "Solar PPA", "Discovery", 220000, "2027-09-30"),
    ("O03", "A02", "Northwind Freight - EV Charging Depot", "EV Charging", "Qualification", 135000, "2027-06-30"),
    ("O04", "A03", "Harbor Point Hotels - Energy Audit", "Energy Audit", "Negotiation", 18000, "2027-01-31"),
    ("O05", "A03", "Harbor Point Hotels - EV Charging Guests", "EV Charging", "Discovery", 60000, "2027-05-31"),
    ("O06", "A04", "Harbor Point Marina - Energy Monitoring", "Energy Monitoring", "Qualification", 12000,
     "2027-04-30"),
    ("O07", "A05", "Granite Ridge - Solar PPA Yard", "Solar PPA", "Proposal", 95000, "2027-04-30"),
    ("O08", "A06", "Maple Crest - Energy Monitoring 6 sites", "Energy Monitoring", "Negotiation", 36000,
     "2027-02-28"),
    ("O09", "A07", "Silverline - Demand Response", "Demand Response", "Proposal", 70000, "2027-03-31"),
    ("O10", "A07", "Silverline - Energy Monitoring", "Energy Monitoring", "Closed Won", 30000, "2026-10-15"),
    ("O11", "A08", "Bluewater - Energy Audit", "Energy Audit", "Qualification", 9000, "2027-02-28"),
    ("O12", "A09", "Copperleaf Schools - Solar PPA 4 campuses", "Solar PPA", "Discovery", 310000, "2027-12-31"),
    ("O13", "A09", "Copperleaf Schools - EV Charging Buses", "EV Charging", "Qualification", 140000, "2027-08-31"),
    ("O14", "A11", "Evergreen Plastics - Demand Response", "Demand Response", "Negotiation", 85000, "2027-01-31"),
    ("O15", "A12", "Summit Ridge - Energy Monitoring Portfolio", "Energy Monitoring", "Proposal", 54000,
     "2027-03-31"),
    ("O16", "A12", "Summit Ridge - EV Charging Residential", "EV Charging", "Discovery", 120000, "2027-10-31"),
    ("O17", "A13", "PRDC - Demand Response", "Demand Response", "Qualification", 250000, "2027-06-30"),
    ("O18", "A14", "Kestrel Auto - EV Charging Dealerships", "EV Charging", "Proposal", 160000, "2027-04-30"),
    ("O19", "A15", "Tidewater - Energy Audit", "Energy Audit", "Closed Lost", 7000, "2026-09-30"),
    ("O20", "A16", "Oakbridge - Energy Monitoring", "Energy Monitoring", "Discovery", 22000, "2027-05-31"),
    ("O21", "A17", "Lumen Retail - Energy Monitoring 40 stores", "Energy Monitoring", "Negotiation", 180000,
     "2027-02-28"),
    ("O22", "A17", "Lumen Retail - Demand Response", "Demand Response", "Discovery", 90000, "2027-09-30"),
    ("O23", "A18", "Fraser Valley Greenhouses - Solar PPA", "Solar PPA", "Qualification", 130000, "2027-07-31"),
    ("O24", "A20", "Westshore - EV Charging Yard", "EV Charging", "Discovery", 110000, "2027-08-31"),
]


@dataclass
class CRM:
    accounts: dict[str, dict] = field(default_factory=dict)
    contacts: dict[str, dict] = field(default_factory=dict)
    opportunities: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def default(cls) -> CRM:
        crm = cls()
        for aid, name, domain, industry, city in ACCOUNTS:
            crm.accounts[aid] = {"id": aid, "name": name, "domain": domain, "industry": industry, "city": city}
        for cid, aid, name, email, title in CONTACTS:
            crm.contacts[cid] = {"id": cid, "account_id": aid, "name": name, "email": email, "title": title}
        for oid, aid, name, product, stage, amount, close in OPPORTUNITIES:
            crm.opportunities[oid] = {"id": oid, "account_id": aid, "name": name, "product": product,
                                      "stage": stage, "amount": amount, "close_date": close}
        return crm

    @classmethod
    def load(cls, path: Path) -> CRM:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(**data)

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.__dict__, indent=1, ensure_ascii=False), encoding="utf-8")

    def open_opportunities(self, account_id: str) -> list[dict]:
        return [o for o in self.opportunities.values() if o["account_id"] == account_id and o["stage"] in OPEN_STAGES]

    def contacts_of(self, account_id: str) -> list[dict]:
        return [c for c in self.contacts.values() if c["account_id"] == account_id]
