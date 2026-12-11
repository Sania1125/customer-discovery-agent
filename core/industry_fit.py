"""Explain testable industry fits without making claims about individual leads."""
from core.map_discovery import matched_workflows

SETTINGS = {
    "Agriculture and farm supplies": "farm supply counters and seasonal purchasing",
    "Auto dealers and workshops": "vehicle intake, repair jobs, and parts counters",
    "Bakeries, sweets and groceries": "daily production and perishable stock",
    "Banks and money services": "branch service desks",
    "Beauty salons and barbers": "salon bookings and client service",
    "Books, stationery and printing": "book and stationery sales or print orders",
    "Caterers and event venues": "event planning and customer orders",
    "Clinics and hospitals": "reception and administrative workflows, away from clinical decisions",
    "Clothing, textiles and footwear": "stock, fittings, and customer orders",
    "Construction and building supplies": "job sites, material orders, and supplier coordination",
    "Courier, freight and logistics": "collection, dispatch, and delivery handoffs",
    "Dentists, laboratories and optical care": "bookings and other front-desk work",
    "Electronics, computers and phones": "device sales, stock, and after-sales service",
    "Engineering and technical services": "job requests and field service",
    "Factories and manufacturers": "production lines, maintenance teams, and supplier orders",
    "Fitness, sports and recreation": "class schedules and membership desks",
    "Fuel stations and energy": "forecourt service and station management",
    "Furniture and home furnishings": "custom orders and showroom operations",
    "Hostels": "hostel reception, room assignments, and resident requests",
    "Hotels": "front-desk, guest service, and room operations",
    "Insurance agencies": "policy inquiries, renewals, and client follow-ups",
    "IT, software and telecommunications": "service requests and client handoffs",
    "Jewellery, watches and gifts": "special orders, shop stock, and repairs",
    "Laundry and cleaning services": "garment intake, cleaning, and pickup",
    "Legal and accounting services": "client intake, document tracking, and deadlines",
    "Marketing, media and creative services": "client briefs and approvals",
    "Other mapped businesses": "the organization's day-to-day operations",
    "Pet shops and veterinary services": "shop stock and appointment booking",
    "Pharmacies": "medicine stock checks and supplier orders",
    "Real estate and property services": "property inquiries, listings, and tenant requests",
    "Repair workshops and trades": "job assignments and repair records",
    "Restaurants and cafés": "order intake, kitchen handoffs, and ingredient stock",
    "Retail and supermarkets": "shelf restocking and checkout operations",
    "Schools and colleges": "attendance, student records, and administration",
    "Travel agencies and tour operators": "enquiries, itineraries, and booking changes",
    "Warehouses": "stock counts and inbound and outbound shipments",
    "Wholesale and markets": "bulk stock, dealer orders, and replenishment",
}


def industry_fit(request, industry, exploratory=False):
    setting = SETTINGS.get(industry, "this industry's everyday operations")
    if not exploratory:
        workflows = [(strength, objective) for strength, industries, objective
                     in matched_workflows(request.problem, request.solution) if industry in industries]
        if workflows:
            _, objective = max(workflows, key=lambda workflow: workflow[0])
            return f"Where to test it: {setting}. Check whether your solution could {objective}."
    return (f"Where to look: {setting}. Ask whether the stated problem occurs there before "
            "testing your proposed solution.")
