"""Named industry groups backed by OpenStreetMap feature tags."""
from collections import defaultdict


# Each entry is (OSM key, accepted values). OSM data controls actual coverage.
GROUPS = {
    "Hostels": {"tourism": "hostel", "building": "dormitory", "amenity": "student_accommodation"},
    "Pharmacies": {"amenity": "pharmacy", "shop": "chemist"},
    "Schools and colleges": {"amenity": "school college university kindergarten language_school"},
    "Restaurants and cafés": {"amenity": "restaurant cafe fast_food food_court ice_cream"},
    "Hotels": {"tourism": "hotel guest_house motel apartment resort"},
    "Clinics and hospitals": {"amenity": "clinic hospital doctors", "healthcare": "clinic hospital doctor"},
    "Retail and supermarkets": {"shop": "supermarket convenience department_store general mall variety_store"},
    "Warehouses": {"building": "warehouse", "industrial": "warehouse"},
    "Agriculture and farm supplies": {"shop": "agrarian farm garden_centre", "office": "agriculture", "craft": "beekeeper"},
    "Auto dealers and workshops": {"shop": "car car_repair car_parts tyres motorcycle motorcycle_repair bicycle"},
    "Bakeries, sweets and groceries": {"shop": "bakery confectionery greengrocer butcher dairy seafood pasta spices cheese"},
    "Banks and money services": {"amenity": "bank bureau_de_change money_transfer", "office": "financial financial_advisor"},
    "Beauty salons and barbers": {"shop": "hairdresser beauty cosmetics perfumery massage tattoo"},
    "Books, stationery and printing": {"shop": "books stationery copyshop newsagent", "craft": "printer bookbinder"},
    "Caterers and event venues": {"amenity": "events_venue banquet_hall", "craft": "caterer", "office": "event_management"},
    "Clothing, textiles and footwear": {"shop": "clothes fabric shoes bag boutique sewing", "craft": "tailor shoemaker dressmaker"},
    "Construction and building supplies": {"shop": "hardware doityourself building_materials paint trade tiles", "craft": "builder plumber electrician roofer painter glaziery",
                                          "office": "architect construction_company"},
    "Courier, freight and logistics": {"office": "logistics courier", "amenity": "post_office", "industrial": "logistics"},
    "Dentists, laboratories and optical care": {"amenity": "dentist", "healthcare": "dentist laboratory optometrist",
                                             "shop": "optician medical_supply hearing_aids"},
    "Electronics, computers and phones": {"shop": "electronics computer mobile_phone hifi appliance",
                                         "craft": "electronics_repair"},
    "Engineering and technical services": {"office": "engineer surveyor", "craft": "metal_construction welder"},
    "Factories and manufacturers": {"man_made": "works", "building": "factory",
                                    "industrial": "factory manufacturing textile steelworks oil_mill sawmill"},
    "Fitness, sports and recreation": {"leisure": "fitness_centre sports_centre sports_hall swimming_pool",
                                      "shop": "sports outdoor"},
    "Fuel stations and energy": {"amenity": "fuel charging_station", "shop": "gas fuel",
                                 "office": "energy_supplier", "industrial": "oil_refinery"},
    "Furniture and home furnishings": {"shop": "furniture kitchen bathroom_furnishing interior_decoration carpet",
                                      "craft": "carpenter cabinet_maker upholsterer"},
    "Insurance agencies": {"office": "insurance"},
    "IT, software and telecommunications": {"office": "it telecommunication",
                                           "shop": "telecommunication"},
    "Jewellery, watches and gifts": {"shop": "jewelry watches gift florist", "craft": "jeweller watchmaker"},
    "Laundry and cleaning services": {"shop": "laundry dry_cleaning", "craft": "cleaning"},
    "Legal and accounting services": {"office": "lawyer accountant notary tax_advisor"},
    "Marketing, media and creative services": {"office": "advertising_agency graphic_design publishing newspaper",
                                               "craft": "photographer signmaker"},
    "Pet shops and veterinary services": {"amenity": "veterinary", "healthcare": "veterinary",
                                         "shop": "pet pet_grooming"},
    "Real estate and property services": {"office": "estate_agent property_management"},
    "Repair workshops and trades": {"craft": "appliance_repair locksmith blacksmith key_cutter",
                                    "shop": "repair locksmith"},
    "Travel agencies and tour operators": {"shop": "travel_agency", "office": "tour_operator"},
    "Wholesale and markets": {"shop": "wholesale", "amenity": "marketplace"},
}

SPECIFIC = {
    industry: tuple((key, value) for key, values in tags.items() for value in values.split())
    for industry, tags in GROUPS.items()
}
OTHER = "Other mapped businesses"
OTHER_KEYS = ("shop", "office", "craft", "company")
EXCLUDED = {"no", "vacant", "disused", "abandoned", "closed", "government", "ngo",
            "association", "political_party", "diplomatic"}
CATEGORIES = dict(sorted(SPECIFIC.items()))
CATEGORIES[OTHER] = ()

TAG_INDUSTRIES = defaultdict(list)
for industry, tags in SPECIFIC.items():
    for tag in tags:
        TAG_INDUSTRIES[tag].append(industry)


def mapped_tags(tags):
    """Return one supporting tag per matching industry."""
    matches = {}
    for key, value in tags.items():
        for industry in TAG_INDUSTRIES.get((key, value), ()):
            matches.setdefault(industry, (key, value))
    if not matches:
        for key in OTHER_KEYS:
            if (value := tags.get(key)) and value not in EXCLUDED:
                return {OTHER: (key, value)}
    return matches


def overpass_filters(category):
    if category != OTHER:
        return [f'["{key}"="{value}"]' for key, value in SPECIFIC[category]]
    filters = []
    for key in OTHER_KEYS:
        known = {value for tag_key, value in TAG_INDUSTRIES if tag_key == key}
        excluded = "|".join(sorted(EXCLUDED | known))
        filters.append(f'["{key}"]["{key}"!~"^({excluded})$"]')
    return filters
